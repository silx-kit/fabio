"""Lossless pixel stacks for fabio-convert. This module never modifies inputs."""
import contextlib
import json
import logging
import os
import struct
import tempfile

import fabio
from fabio.edfimage import NUMPY_EDF_DTYPE, EdfFrame, EdfImage
from fabio.tifimage import TifImage

logger = logging.getLogger("fabio-convert")
# Structural EDF fields describe the old storage, not the acquisition.
_EDF_STORAGE = {
    "HEADERID", "IMAGE", "BYTEORDER", "DATATYPE", "SIZE", "COMPRESSION",
    "EDF_HEADERSIZE", "EDF_BINARYSIZE", "EDF_DATABLOCKID", "EDF_DATAFORMATVERSION",
    "EDF_BINARYFILENAME", "EDF_BINARYFILEPOSITION", "EDF_BINARYFILESIZE",
}
# Recomputed TIFF layout tags; selected descriptive/acquisition tags travel separately.
_TIFF_LAYOUT = {254, 256, 257, 258, 259, 262, 266, 273, 274, 277, 278, 279,
                282, 283, 284, 296, 317, 322, 323, 324, 325, 339}
_TIFF_TEXT = {269: "DocumentName", 270: "ImageDescription", 271: "Make", 272: "Model",
              285: "PageName", 305: "Software", 306: "DateTime", 315: "Artist",
              316: "HostComputer", 33432: "Copyright"}


def _tifffile():
    try:
        import tifffile
    except ImportError as err:
        raise ValueError("TIFF merging requires the optional tifffile package") from err
    return tifffile


def _edf_storage(key):
    return key.upper() in _EDF_STORAGE or key.upper().startswith("DIM_")


def _tiff_frames(path):
    # Do not silently discard private acquisition tags or interpret a colour
    # channel/thumbnail as another detector image. Read each page explicitly.
    with _tifffile().TiffFile(path) as tif, open(path, "rb") as raw:
        if tif.is_ome or tif.is_imagej:
            raise ValueError("TIFF stack-level metadata is not supported")
        size = os.fstat(raw.fileno()).st_size
        layout = tif.tiff
        raw.seek(8 if tif.is_bigtiff else 4)
        expected = struct.unpack(layout.offsetformat, raw.read(layout.offsetsize))[0]
        if expected == 0:
            raise ValueError("empty TIFF page chain")
        seen = set()
        for page in tif.pages:
            # tifffile may warn and stop at a broken link, even when only
            # the *next* directory was lost. The chain must end with zero.
            if page.offset != expected or expected in seen:
                raise ValueError("broken or cyclic TIFF page chain")
            seen.add(expected)
            raw.seek(expected)
            entries = struct.unpack(layout.tagnoformat, raw.read(layout.tagnosize))[0]
            tail = expected + layout.tagnosize + entries * layout.tagsize
            if tail + layout.offsetsize > size:
                raise ValueError("truncated TIFF directory")
            raw.seek(tail)
            expected = struct.unpack(layout.offsetformat, raw.read(layout.offsetsize))[0]
            if expected and expected + layout.tagnosize + layout.offsetsize > size:
                raise ValueError("truncated subsequent TIFF directory")
            if any(off <= 0 or length <= 0 or off + length > size
                   for off, length in zip(page.dataoffsets, page.databytecounts)):
                raise ValueError("missing or truncated TIFF pixel segment")
            tags = page.tags
            if len(list(tags)) != len(set(tags.keys())):
                raise ValueError("duplicate TIFF tags would make metadata ambiguous")
            if page.is_shaped:
                # A tifffile shape descriptor may refer to planes outside
                # this page. Carrying it into a different stack is incorrect.
                shape = json.loads(page.description).get("shape")
                if shape != list(page.shape):
                    raise ValueError("multi-page TIFF shape metadata is not supported")
            unknown = set(tags.keys()) - _TIFF_LAYOUT - _TIFF_TEXT.keys()
            if unknown:
                raise ValueError(f"unsupported TIFF metadata tag(s): {sorted(unknown)}")
            if (page.photometric != 1 or tags.valueof(274, 1) != 1
                    or tags.valueof(254, 0) != 0 or page.samplesperpixel != 1):
                raise ValueError("requires ordinary top-left, grayscale black-is-zero TIFF pages")
            text = {name: tags[code].value for code, name in _TIFF_TEXT.items() if code in tags}
            for code, name in [(282, "XResolution"), (283, "YResolution"), (296, "ResolutionUnit")]:
                if code in tags:
                    text[name] = tags[code].value
            yield page.asarray(), text, True
        if expected:
            raise ValueError("unterminated TIFF page chain")


def _frames(paths):
    for path in paths:
        with fabio.open(path) as source:
            if type(source) is TifImage:
                yield from _tiff_frames(path)
                continue
            if isinstance(source, TifImage):
                raise ValueError("vendor-specific TIFF metadata is outside the merge profile")
            if getattr(source, "incomplete_file", False) or source.nframes < 1:
                raise ValueError(f"incomplete or empty image: {path}")
            for frame in source.frames():
                data = frame.data
                if data is None or getattr(frame, "incomplete_data", False):
                    raise ValueError(f"incomplete frame: {path}")
                header = dict(frame.header)
                if isinstance(source, EdfImage):
                    header = {k: v for k, v in header.items() if not _edf_storage(k)}
                yield data, header, False


def _edf_header(header):
    result = {}
    for key, value in header.items():
        if not isinstance(key, str) or _edf_storage(key) or "DIM_" in key.upper():
            raise ValueError(f"unrepresentable EDF header key: {key!r}")
        value = str(value)
        for s, forbidden in ((key, "={};"), (value, "{};")):
            if (s.strip() != s or not s.isascii() or not s.isprintable()
                    or any(c in s for c in forbidden)):
                raise ValueError(f"unrepresentable EDF header field: {key!r}")
        if not key:
            raise ValueError("empty EDF header key")
        result[key] = value
    return result


def _tiff_options(header, is_tiff):
    if not is_tiff:
        # Retain FabIO's descriptive header as a per-page JSON object. Reject
        # unsupported values instead of silently stringifying or dropping them.
        if any(not isinstance(key, str) for key in header):
            raise ValueError("TIFF description requires string keys")
        return {"description": json.dumps(header, ensure_ascii=True, allow_nan=False),
                "software": "FabIO"}
    remaining = dict(header)
    options = {"description": remaining.pop("ImageDescription", None),
               "software": remaining.pop("Software", False),
               "datetime": remaining.pop("DateTime", None)}
    xr, yr = remaining.pop("XResolution", None), remaining.pop("YResolution", None)
    if xr is not None or yr is not None:
        if xr is None or yr is None:
            raise ValueError("incomplete TIFF resolution pair")
        options["resolution"] = (xr, yr)
    options["resolutionunit"] = remaining.pop("ResolutionUnit", None)
    options["extratags"] = [(code, "s", 0, remaining[name], False)
                           for code, name in _TIFF_TEXT.items() if name in remaining]
    return options


def _write(paths, output_format, path):
    # Stream a frame at a time, allowing the native source codec its own cache.
    spec, count = None, 0
    with contextlib.ExitStack() as stack:
        if output_format == "edfimage":
            writer = stack.enter_context(open(path, "wb")) if path is not None else None
            container = EdfImage()
        else:
            tifffile = _tifffile()
            writer = stack.enter_context(tifffile.TiffWriter(path)) if path is not None else None
        for data, header, is_tiff in _frames(paths):
            if data.ndim != 2 or not all(data.shape):
                raise ValueError("merge requires nonempty 2-D grayscale images")
            dtype = data.dtype.newbyteorder("=")
            frame_spec = (data.shape, dtype)
            if spec is not None and frame_spec != spec:
                raise ValueError(f"frame shape or dtype mismatch: {frame_spec} != {spec}")
            spec = frame_spec
            if output_format == "edfimage":
                if dtype.name not in NUMPY_EDF_DTYPE:
                    raise ValueError(f"unsupported EDF dtype: {dtype}")
                metadata = _edf_header(header)
                if writer is not None:
                    frame = EdfFrame(data.astype(dtype, copy=False), metadata)
                    frame._set_container(container, count)
                    writer.write(frame.get_edf_block())
            else:
                if dtype.kind not in "uif" or dtype.itemsize not in (1, 2, 4, 8):
                    raise ValueError(f"unsupported TIFF dtype: {dtype}")
                options = _tiff_options(header, is_tiff)
                if writer is not None:
                    writer.write(data, photometric="minisblack", metadata=None, **options)
            count += 1
        if count < 2:
            raise ValueError("merge requires at least two frames")
    return count


def merge_files(options):
    dest = os.path.abspath(options.output)
    tmp = None
    try:
        for src in options.images:
            if not os.path.isfile(src):
                raise ValueError(f"input is not a regular file: {src}")
            if (os.path.normcase(os.path.realpath(src)) == os.path.normcase(os.path.realpath(dest))
                    or (os.path.exists(dest) and os.path.samefile(src, dest))):
                raise ValueError("output aliases an input file")
        if os.path.lexists(dest):
            if options.no_clobber and not options.interactive and os.path.isfile(dest):
                return True
            raise ValueError("merge requires a new destination (never overwrites existing files)")
        if not options.dry_run:
            fd, tmp = tempfile.mkstemp(prefix=".fabio-merge-", dir=os.path.dirname(dest))
            os.close(fd)
        count = _write(options.images, options.format, tmp)
        if not options.dry_run:
            # Atomic no-replace publish, even if another writer created dest
            # since the check. Both names are on the same filesystem.
            os.link(tmp, dest)
        if options.verbose:
            print(f"{'Validated' if options.dry_run else 'Merged'} {count} frames: {dest}")
        return True
    except Exception as err:
        logger.error("Merging images failed: %s", err)
        logger.debug("Backtrace", exc_info=True)
        return False
    finally:
        if tmp is not None:
            os.unlink(tmp)
