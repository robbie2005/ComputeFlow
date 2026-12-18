"""Portable exports of run metrics. No chat content is recorded here."""
import csv
import io
from datetime import datetime, timezone


def export_csv(rows):
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['timestamp_utc', 'model', 'task', 'tokens', 'tokens_per_second',
                     'latency_seconds', 'queue_seconds'])
    for timestamp, model, *metrics in rows:
        if model.lstrip().startswith(('=', '+', '-', '@')):
            model = "'" + model
        writer.writerow([datetime.fromtimestamp(timestamp, timezone.utc).isoformat(),
                         model, *metrics])
    return output.getvalue().encode('utf-8')
