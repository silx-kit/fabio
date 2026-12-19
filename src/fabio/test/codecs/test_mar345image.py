#!/usr/bin/env python
#
#    Project: Fable Input Output
#             https://github.com/silx-kit/fabio
#
#    Copyright (C) European Synchrotron Radiation Facility, Grenoble, France
#
#    Principal author:       Jérôme Kieffer (Jerome.Kieffer@ESRF.eu)
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.
"""
# Unit tests

# builds on stuff from ImageD11.test.testpeaksearch
28/11/2014
"""

import io
import logging
import os
import struct
import unittest

import numpy

import fabio
from fabio.fabioutils import ENDIANNESS
from fabio.mar345image import mar345image

from ..utilstest import UtilsTest

logger = logging.getLogger(__name__)

# filename dim1 dim2 min max mean stddev
TESTIMAGES = """example.mar2300     2300 2300 0 999999 180.15 4122.67
                example.mar2300.bz2 2300 2300 0 999999 180.15 4122.67
                example.mar2300.gz  2300 2300 0 999999 180.15 4122.67
                Fe3O4_023_101.mar2560 2560 3072 0 258253 83.61749 198.29895739775
                Fe3O4_023_101.mar2560.bz2 2560 3072 0 258253 83.61749 198.29895739775
                Fe3O4_023_101.mar2560.gz 2560 3072 0 258253 83.61749 198.29895739775"""
# Fe3O4_023_101.mar2560 is a pathological file from Mar555


class TestMar345(unittest.TestCase):
    def setUp(self):
        """
        download images
        """
        self.mar345 = UtilsTest.getimage("example.mar2300.bz2")[:-4]
        self.mar555 = UtilsTest.getimage("Fe3O4_023_101.mar2560.bz2")[:-4]

    def tearDown(self):
        unittest.TestCase.tearDown(self)
        self.mar345 = self.mar555 = None

    def test_read(self):
        """
        Test the reading of Mar345 images
        """
        for line in TESTIMAGES.split("\n"):
            vals = line.strip().split()
            name = vals[0]
            dim1, dim2 = [int(x) for x in vals[1:3]]
            shape = dim2, dim1
            mini, maxi, mean, stddev = [float(x) for x in vals[3:]]
            obj = mar345image()
            obj.read(UtilsTest.getimage(name))

            self.assertAlmostEqual(
                mini, obj.getmin(), 2, f"getmin [{mini},{obj.getmin()}]"
            )
            self.assertAlmostEqual(
                maxi, obj.getmax(), 2, f"getmax [{maxi},{obj.getmax()}]"
            )
            self.assertAlmostEqual(
                mean, obj.getmean(), 2, f"getmean [{mean},{obj.getmean()}]"
            )
            self.assertAlmostEqual(
                stddev,
                obj.getstddev(),
                2,
                f"getstddev [{stddev},{obj.getstddev()}]",
            )
            self.assertEqual(shape, obj.shape, "shape")

    def test_write(self):
        "Test writing with self consistency at the fabio level"
        for line in TESTIMAGES.split("\n"):
            logger.debug("Processing file: %s", line)
            vals = line.split()
            name = vals[0]
            obj = mar345image()
            obj.read(os.path.join(os.path.dirname(self.mar345), name))
            obj.write(os.path.join(UtilsTest.tempdir, name))
            other = mar345image()
            other.read(os.path.join(UtilsTest.tempdir, name))
            if abs(obj.data - other.data).max():
                logger.error(
                    "data for %s are not the same %s",
                    line,
                    numpy.where(obj.data - other.data),
                )
            self.assertEqual(abs(obj.data - other.data).max(), 0, "data are the same")
            for key in obj.header:
                if key == "filename":
                    continue
                self.assertTrue(key in other.header, f"Key {key} is in header")
                self.assertEqual(
                    obj.header[key],
                    other.header[key],
                    f"value are the same for key {key}: [{obj.header[key]}|{other.header[key]}]",
                )

            os.unlink(os.path.join(UtilsTest.tempdir, name))

    def test_byteswap_write(self):
        "Test writing with self consistency at the fabio level"
        for line in TESTIMAGES.split("\n"):
            logger.debug("Processing file: %s", line)
            vals = line.split()
            name = vals[0]
            obj = mar345image()
            obj.read(os.path.join(os.path.dirname(self.mar345), name))
            # obj.byteorder = ">" if obj.byteorder == "<" else "<"
            obj.write(os.path.join(UtilsTest.tempdir, name))
            other = mar345image()
            other.read(os.path.join(UtilsTest.tempdir, name))
            self.assertEqual(abs(obj.data - other.data).max(), 0, "data are the same")
            for key in obj.header:
                if key == "filename":
                    continue
                self.assertTrue(key in other.header, f"Key {key} is in header")
                self.assertEqual(
                    obj.header[key],
                    other.header[key],
                    f"value are the same for key {key}: [{obj.header[key]}|{other.header[key]}]",
                )

            os.unlink(os.path.join(UtilsTest.tempdir, name))

    @unittest.skip("very slow test")
    def test_memoryleak(self):
        """
        This test takes a lot of time, so only in debug mode.
        """
        N = 1000
        if logger.getEffectiveLevel() <= logging.INFO:
            logger.debug("Testing for memory leak")
            for i in range(N):
                _img = fabio.open(self.mar345)
                print(f"reading #{i}/{N}")

    def test_aux(self):
        """test auxillary functions"""
        from fabio.ext import mar345_IO

        shape = 120, 130
        size = shape[0] * shape[1]
        img = numpy.random.randint(0, 32000, size).astype("int16")
        b = mar345_IO.precomp(img, shape[-1])
        c = mar345_IO.postdec(b, shape[-1])
        self.assertEqual(
            abs(c - img).max(), 0, "pre-compression and post-decompression works"
        )

        a = mar345_IO.calc_nb_bits(numpy.arange(8).astype("int32"), 0, 8)
        self.assertEqual(a, 32, "8*4")

        a = mar345_IO.calc_nb_bits(numpy.arange(10).astype("int32"), 0, 10)
        self.assertEqual(a, 50, "10*5")

        a = mar345_IO.calc_nb_bits(numpy.arange(50).astype("int32"), 0, 50)
        self.assertEqual(a, 350, 50 * 7)

        img = img.reshape(shape)
        cmp_ccp4 = mar345_IO.compress_pck(img, use_CCP4=True)
        cmp_fab = mar345_IO.compress_pck(img, use_CCP4=False)
        delta = abs(len(cmp_fab) - len(cmp_ccp4))
        if len(cmp_fab) > len(cmp_ccp4):
            logger.error("len(fabio): %s len(ccp4):%s", len(cmp_fab), len(cmp_ccp4))
        self.assertLessEqual(delta, 10, "Compression by FabIO is similar to CCP4")
        img_c_c = mar345_IO.uncompress_pck(cmp_ccp4, overflowPix=False, use_CCP4=True)
        delta = img_c_c - img
        ok = abs(delta).ravel()
        if ok.max() > 0:
            logger.error("img_c_c: %s %s", *numpy.where(delta))
        self.assertEqual(ok.max(), 0, "Compression CCP4 decompression CCP4")

        img_c_f = mar345_IO.uncompress_pck(cmp_ccp4, overflowPix=False, use_CCP4=False)
        delta = img_c_f - img
        ok = abs(delta).ravel()
        if ok.max() > 0:
            logger.error("img_c_f: %s %s", *numpy.where(delta))
        self.assertEqual(ok.max(), 0, "Compression CCP4 decompression Cython")

        img_f_c = mar345_IO.uncompress_pck(cmp_fab, overflowPix=False, use_CCP4=True)
        delta = img_f_c - img
        ok = abs(delta).ravel()
        if ok.max() > 0:
            logger.error("img_f_c: %s %s", *numpy.where(delta))
        self.assertEqual(ok.max(), 0, "Compression Cython decompression CCP4")

        img_f_f = mar345_IO.uncompress_pck(cmp_fab, overflowPix=False, use_CCP4=False)
        delta = img_f_f - img
        ok = abs(delta).ravel()
        if ok.max() > 0:
            logger.error("img_f_f: %s %s", *numpy.where(delta))
        self.assertEqual(ok.max(), 0, "Compression Cython decompression Cython")


class TestMar345Header(unittest.TestCase):
    @staticmethod
    def _build_synthetic_header(byteorder_prefix: str = "<", extra_lines: bytes = b"") -> io.BytesIO:
        bin_hdr = struct.pack(
            f"{byteorder_prefix}16i",
            1234,
            2300,
            0,
            1,
            0,
            2300 * 2300,
            150,
            150,
            1000,
            200000,
            0,
            0,
            0,
            0,
            0,
            0,
        )
        ascii_hdr = (
            b"mar research\n"
            b"PROGRAM         mar345\n"
            b"FORMAT          2300 PCK 5290000\n"
            + extra_lines
            + b"END OF HEADER\n"
        )
        body = bin_hdr + ascii_hdr
        return io.BytesIO(body + b"\x00" * (4096 - len(body)))

    def test_readheader_exact_format_key(self):
        img = mar345image()
        stream = self._build_synthetic_header(
            extra_lines=(
                b"FORM            custom\n"
                b"MAT             999 BAD 0\n"
                b"AT              1\n"
                b"OR              2\n"
            )
        )
        hdr = img._readheader(stream)
        self.assertEqual(hdr["DIM"], "2300")
        self.assertEqual(hdr["FORMAT_TYPE"], "PCK")
        self.assertEqual(hdr["NO_PIXELS"], "5290000")
        self.assertEqual(img.byteorder, ENDIANNESS.LITTLE)

    def test_readheader_big_endian_byteorder(self):
        img = mar345image()
        img._readheader(self._build_synthetic_header(byteorder_prefix="<"))
        self.assertEqual(img.byteorder, ENDIANNESS.LITTLE)

        stream = self._build_synthetic_header(byteorder_prefix=">")
        hdr = img._readheader(stream)
        self.assertEqual(img.byteorder, ENDIANNESS.BIG)
        self.assertFalse(hasattr(img, "byte_order"))
        self.assertEqual(hdr["NumPixels"], str(2300 * 2300))
        self.assertEqual(hdr["Mode"], "Dose")
        self.assertEqual(hdr["FORMAT_TYPE"], "PCK")
        self.assertEqual(img._shape, (2300, 2300))


def suite():
    loadTests = unittest.defaultTestLoader.loadTestsFromTestCase
    testsuite = unittest.TestSuite()
    testsuite.addTest(loadTests(TestMar345))
    testsuite.addTest(loadTests(TestMar345Header))
    return testsuite


if __name__ == "__main__":
    runner = unittest.TextTestRunner()
    runner.run(suite)
