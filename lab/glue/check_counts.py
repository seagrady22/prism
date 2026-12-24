"""Independent counting identities for the two finite populations in the paper."""
from math import comb, factorial
from pathlib import Path
import json


def check():
    saved = json.loads(Path(__file__).with_name('counts.json').read_text(encoding='utf-8'))
    two = (16**4 - 3 * 12**4 + 2 * 10**4) // factorial(4)
    three = 2**4 * (4 * 24 + 4 * 3 * 12 + 24) // factorial(4)
    assert saved['tables'] == {'fixed_2_adaptive_2': two, 'fixed_3_adaptive_3': three,
                               'fixed_3_adaptive_2': comb(16, 4) - two - three}
    different = 0
    for n in range(8, 13):
        for mask in range(1 << n):
            word = format(mask, f'0{n}b')
            different += word.count('1') - max(map(len, word.split('0')))
    assert different == saved['windows']['endpoints']['stop_changed']
    assert saved['windows']['totals']['window_cases'] == sum(
        (1 << n) * n * (n + 1) for n in range(1, 13))
    print('Confirmed the binary-table counts, temporal population and stop disagreements.')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run with assertions enabled')
    check()
