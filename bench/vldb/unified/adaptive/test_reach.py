"""Exhaustive checks for the independent layer oracle."""
from itertools import product
from unittest import TestCase

from reach_oracle import bfs, optimum


class Certificates(TestCase):
    def test_strict_distance_is_independent_of_seed(self):
        chain = {0:[1],1:[2]}
        self.assertEqual(bfs(chain,0),([[0],[1],[2]],{1:1,2:2}))
        chain[2] = [0]
        self.assertEqual(bfs(chain,0),([[0],[1],[2]],{1:1,2:2,0:3}))
        chain[0] += [0]
        self.assertEqual(bfs(chain,0),([[0],[1],[2]],{0:1,1:1,2:2}))

    def test_minimum_over_all_depth_assignments(self):
        pairs = [(0,0,1),(0,1,2),(1,0,3),(1,1,4),(0,0,5)]
        for a,b,c,d in product(range(4),repeat=4):
            matrix = [[a,b],[c,d]]
            stop = [[3,3],[3,3]]
            best = min(sum(x) for x in product(range(4),repeat=4)
                       if all((x[i]+x[j+2]>=matrix[i][j] if matrix[i][j]
                               else max(x[i],x[j+2])==3)
                              for i,j,_ in pairs))
            self.assertEqual(optimum(stop,matrix,pairs)["optimum"],best)

    def test_one_cheap_exhaustion_covers_many_absences(self):
        negative = [[0,0,0],[0,0,0]]
        edges = [(i,j,1) for i in range(2) for j in range(3)]
        cost = optimum([[1,20],[2,3,4]],negative,edges)
        self.assertEqual(cost["optimum"],9)
        selective = optimum([[1,20],[2,3,4]],negative,edges[:4])
        self.assertEqual(selective["optimum"],3)
