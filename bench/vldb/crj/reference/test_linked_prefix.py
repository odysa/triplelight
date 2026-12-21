import unittest

from linked_prefix import prefix_125
from prepare import Case


class LinkedPrefix(unittest.TestCase):
    def test_prefix_strips_only_the_fixed_tail_of_the_selected_query(self):
        base = b"SELECT * WHERE { ?x1 <urn:a> ?x2 . ?x1 (<urn:b>)+ ?x2 . "
        tail = b"?x2 (<urn:c>)+ <urn:d> .  }"
        case = Case("c2rpqs", 125, base + tail)
        prefix = prefix_125(case)
        self.assertEqual(prefix.query, base + b"}")
        self.assertEqual(prefix.variables, case.variables)
        for other in (Case("c2rpqs", 124, case.query), prefix,
                      Case("c2rpqs", 125, base + tail.replace(b"<urn:d>", b"?x3")),
                      Case("c2rpqs", 125, base + tail.replace(b"+", b"*"))):
            with self.assertRaises(ValueError):
                prefix_125(other)
