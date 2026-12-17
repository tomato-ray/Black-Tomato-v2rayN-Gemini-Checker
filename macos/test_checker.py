import json
import unittest
from checker import parse, clean
from summary import summarize


def sample(country, code):
    terms = f'<a>Country version:</a> {country}</p>'
    gemini = json.dumps({'vXmutd': f'%.@."{code}"', 'rtQCxc': -480})
    return parse(terms, gemini)


class RegionTests(unittest.TestCase):
    def test_us(self):
        self.assertEqual(sample('United States', 'US'), ('United States', 'US', '-480', '双源美国'))

    def test_unknown(self):
        self.assertEqual(sample('United States', 'ZZ')[-1], '仅条款页美国')

    def test_conflicting_signals(self):
        self.assertEqual(sample('China', 'US')[-1], '检测到中国大陆')
        self.assertEqual(sample('United States', 'CN')[-1], '检测到中国大陆')

    def test_missing(self):
        self.assertEqual(parse('', '', 'HTTP 429', '请求超时'), ('HTTP 429', '请求超时', '—', '待核实'))

    def test_control_chars(self):
        self.assertEqual(clean('a\nb\x1b'), 'ab')

    def test_summary(self):
        self.assertIn('双源美国 1 个', summarize(['A  |  双源美国', 'B  |  待核实']))


if __name__ == '__main__':
    unittest.main()
