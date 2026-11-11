"""Fail CI if the output contract or a purported successful collection is invalid."""
import csv
import json
from pathlib import Path


def validate(directory='output'):
    directory = Path(directory)
    data = json.loads((directory / 'latest.json').read_text(encoding='utf-8'))
    with (directory / 'latest.csv').open(encoding='utf-8-sig', newline='') as f:
        csv_rows = list(csv.DictReader(f))
    rows = data['articles']
    assert data['count'] == len(rows) == len(csv_rows), 'JSON/CSV counts differ'
    assert rows, 'No articles collected'
    assert any(s['status'] == 'success' and s['count'] > 0 for s in data['sources']), 'No successful source'
    assert len({r['article_id'] for r in rows}) == len(rows), 'Duplicate article IDs'
    for row, csv_row in zip(rows, csv_rows):
        assert row['title'] and row['url'].startswith('https://www.hkej.com/'), 'Invalid article'
        assert row['article_id'] == csv_row['article_id'] and row['url'] == csv_row['url'], 'CSV mismatch'
        assert bool(row['publication_time']) == row['publication_time_verified'], 'Unverified date mislabeled'
        assert row['text_access'] in ('headline_only', 'public_summary', 'public_full_text'), 'Unknown access'
        assert row['full_text_verified'] == (row['text_access'] == 'public_full_text'), 'Full-text mismatch'
    for filename in ('collection.log', 'summary.md'):
        assert (directory / filename).is_file(), f'Missing {filename}'
    print(f"Validated {len(rows)} articles; status={data['status']}; dates={data['article_dates']}")
    if data['status'] != 'success':
        print('::warning::Partial collection. Read source errors, unverified dates and link counts in summary.')
    return data


if __name__ == '__main__':
    validate()
