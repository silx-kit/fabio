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
#
"""

Test for PNM images.

Jerome Kieffer, 04/12/2014
"""

__author__ = "Jérôme Kieffer"
__date__ = "27/10/2025"

import logging
import os
import unittest

import numpy

from fabio.openimage import openimage
from fabio.pnmimage import pnmimage

from ..utilstest import UtilsTest

logger = logging.getLogger(__name__)


class TestPNM(unittest.TestCase):
    """basic test"""

    results = (
        """image0001.pgm  1024 1024  0  28416 353.795654296875   2218.0290682517543"""
    )

    def setUp(self):
        """Download files"""
        self.fn = {}
        for j in self.results.split("\n"):
            i = j.split()[0]
            self.fn[i] = UtilsTest.getimage(i + ".bz2")[:-4]
        for i in self.fn:
            assert os.path.exists(self.fn[i])

    def test_read(self):
        """check we can read pnm images"""
        vals = self.results.split()
        name = vals[0]
        dim1, dim2 = [int(x) for x in vals[1:3]]
        shape = dim2, dim1
        mini, maxi, mean, stddev = [float(x) for x in vals[3:]]
        obj = openimage(self.fn[name])
        self.assertAlmostEqual(mini, obj.getmin(), 4, "getmin")
        self.assertAlmostEqual(maxi, obj.getmax(), 4, "getmax")
        self.assertAlmostEqual(mean, obj.getmean(), 4, "getmean")
        self.assertAlmostEqual(stddev, obj.getstddev(), 4, "getstddev")
        self.assertEqual(shape, obj.shape)

    def test_write(self):
        pnmfile = os.path.join(UtilsTest.tempdir, "pnmfile.pnm")
        shape = (9, 11)
        size = shape[0] * shape[1]
        data = numpy.random.randint(0, 65000, size=size).reshape(shape)
        pnmimage(data=data).save(pnmfile)
        with openimage(pnmfile) as pnm:
            self.assertTrue(numpy.allclose(data, pnm.data), "data are the same")
        if os.path.exists(pnmfile):
            os.unlink(pnmfile)


class TestSyntheticPNM(unittest.TestCase):
    """Images built in the tests, no download needed"""

    def test_read_plain(self):
        """Plain (ASCII) images: line breaks do not have to match the rows"""
        pnmfile = os.path.join(UtilsTest.tempdir, "plain.pnm")
        gray = numpy.arange(1, 13).reshape(3, 4)
        bits = numpy.array([[1, 0, 1, 0], [0, 1, 0, 1], [1, 1, 0, 0]])
        for content, expected, dtype in (
            (b"P2\n4 3\n255\n1 2 3 4\n5 6 7 8\n9 10 11 12\n", gray, numpy.uint8),
            (b"P2\n4 3\n255\n1 2 3 4 5 6 7\n8 9 10 11 12\n", gray, numpy.uint8),
            (
                b"P2\n4 3\n1200\n100 200 300 400\n500 600 700 800\n900 1000 1100 1200\n",
                100 * gray,
                numpy.uint16,
            ),
            (b"P1\n4 3\n1 0 1 0\n0 1 0 1\n1 1 0 0\n", bits, numpy.uint8),
            (b"P1\n4 3\n1010\n0101\n1100\n", bits, numpy.uint8),
        ):
            with self.subTest(content=content):
                with open(pnmfile, "wb") as f:
                    f.write(content)
                with openimage(pnmfile) as pnm:
                    self.assertEqual(pnm.data.dtype, dtype)
                    self.assertEqual(pnm.data.tolist(), expected.tolist())
        os.unlink(pnmfile)

    def test_read_comment(self):
        """Comments are allowed in the header"""
        pnmfile = os.path.join(UtilsTest.tempdir, "comment.pnm")
        expected = numpy.arange(35, 47).reshape(3, 4)  # starts with b"#"
        for header in (b"P5\n# comment\n4 3\n255\n", b"P5\n4 3 # comment\n255\n"):
            with self.subTest(header=header):
                with open(pnmfile, "wb") as f:
                    f.write(header + expected.astype(numpy.uint8).tobytes())
                with openimage(pnmfile) as pnm:
                    self.assertEqual(pnm.data.tolist(), expected.tolist())
        os.unlink(pnmfile)

    def test_read_truncated(self):
        """Truncated files raise an error"""
        pnmfile = os.path.join(UtilsTest.tempdir, "truncated.pnm")
        for content in (b"P2\n4 3\n", b"P2\n4 3\n255\n1 2 3 4\n", b"P1\n4 3\n1010\n"):
            with self.subTest(content=content):
                with open(pnmfile, "wb") as f:
                    f.write(content)
                with self.assertRaises(OSError):
                    pnmimage().read(pnmfile)
        os.unlink(pnmfile)


def suite():
    loadTests = unittest.defaultTestLoader.loadTestsFromTestCase
    testsuite = unittest.TestSuite()
    testsuite.addTest(loadTests(TestPNM))
    testsuite.addTest(loadTests(TestSyntheticPNM))
    return testsuite


if __name__ == "__main__":
    runner = unittest.TextTestRunner()
    runner.run(suite())
