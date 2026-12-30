"""Run from a terminal with python3 test_engine.py. No Krita needed."""
import unittest
from itertools import combinations
from random import Random
import engine


class TestValues(unittest.TestCase):
    def test_grouping(self):
        image = bytes([66,71,133,138,207,214])
        out, cuts, rows = engine.group(image,3)
        self.assertEqual(list(engine.group(image,3,True)[0]),[44,44,125,125,236,236])
        self.assertEqual(len(set(out)),3)
        self.assertEqual(len(cuts),2)

    def test_optimal(self):
        rng = Random(23)
        def error(parts):
            return sum(sum((x-sum(p)/len(p))**2 for x in p) for p in parts)
        for k in range(2,5):
            for _ in range(10):
                a = sorted(rng.choices(range(256),k=10))
                def split(c):
                    return [a[i:j] for i,j in zip((0,)+c,c+(len(a),))]
                best = min(error(split(c)) for c in combinations(range(1,len(a)),k-1))
                cuts = engine.group(bytes(a),k)[1]
                actual = error(split(tuple(sum(v<t for v in a) for t in cuts)))
                self.assertAlmostEqual(actual,best)

    def test_flat(self):
        self.assertEqual(engine.group(bytes([99]*10),8)[0],bytes([99]*10))
        self.assertEqual(engine.luma(bytes([255,0,0,255,0,0,0,0])),bytes([54,255]))

    def test_edge(self):
        img = bytes([66,71,66,71,66,133,133,133,133,133]*10)
        output = engine.smooth(img,10,10,1)
        self.assertLess(output[44],75)
        self.assertGreater(output[45],130)


if __name__ == '__main__':
    unittest.main()
