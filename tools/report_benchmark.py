"""Aggregate-only pilot. Input CSV: path,statement_type. Keep it private."""
import argparse
import csv
import json
import time
from collections import Counter
from pathlib import Path
from nilefinreports import collection, secure_pdf


def benchmark(manifest):
    counts = Counter()
    seen = set()
    elapsed = []
    with manifest.open(encoding='utf-8-sig', newline='') as stream:
        for record in csv.DictReader(stream):
            expected = record['statement_type']
            if expected not in ('standalone','consolidated'):
                raise ValueError('Use standalone or consolidated')
            start = time.perf_counter()
            result = secure_pdf.extract((manifest.parent / record['path']).absolute(), max_pages=6, dpi=200)
            elapsed.append(time.perf_counter()-start)
            if result['sha256'] in seen:
                raise ValueError('Duplicate report in sample')
            seen.add(result['sha256'])
            counts[expected] += 1
            counts.update(result['page_methods'])
            counts['candidates'] += len(result['candidates'])
            scope = collection.classify('document.pdf', [], '\n'.join(result['page_texts']))['statement_type']
            counts['correct' if scope == expected else 'abstained' if scope == 'unknown' else 'incorrect'] += 1
    if not seen:
        raise ValueError('Empty benchmark')
    return dict(documents=len(seen), counts=dict(counts), seconds=round(sum(elapsed), 3))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    print(json.dumps(benchmark(parser.parse_args().manifest), indent=2))
