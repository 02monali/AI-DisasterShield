"""Image decoder validation, readiness, and privacy regression against the public preview."""
# ruff: noqa: F401, F811
import io
import json
from pathlib import Path

import pytest
import requests
from PIL import Image
from test_disastershield_regression import BASE_URL, api, auth, records


def test_health_readiness_details():
    response = requests.get(BASE_URL + '/api/health', timeout=30)
    assert response.status_code == 200
    assert response.json()['checks'] == {'database': 'ready', 'authentication': 'configured'}


def test_map_and_nearby_privacy(auth):
    for path, key in [('/map-data', 'incidents'), ('/dashboard/citizen', 'nearby_incidents')]:
        response = api(auth, 'citizen', 'GET', path)
        assert response.status_code == 200
        assert response.json()[key]
        assert all(not {'reporter_name', 'reporter_id', 'photo_id'} & item.keys() for item in response.json()[key])


@pytest.mark.parametrize('kind', ['JPEG', 'WEBP', 'JPEG_TRUNCATED'])
def test_malformed_images(auth, records, kind):
    output = io.BytesIO()
    fmt = 'JPEG' if kind.startswith('JPEG') else 'WEBP'
    Image.new('RGB', (32, 32), '#884422').save(output, format=fmt)
    data = output.getvalue()
    data = data[:-20] if kind == 'JPEG_TRUNCATED' else data[:30]
    response = api(auth, 'citizen', 'POST', '/incidents', data={
        'disaster_type': 'Other', 'description': 'TEST_Iteration3 malformed image validation',
        'location_name': 'TEST_Iteration3 image', 'latitude': 18.52, 'longitude': 73.85, 'severity': 'Low'
    }, files={'photo': ('TEST_malformed.' + fmt.lower(), data, 'image/jpeg' if fmt == 'JPEG' else 'image/webp')})
    if response.status_code == 201:
        doc = response.json()
        records['incidents'].append(doc['id'])
        records['files'].append(doc['photo_id'])
        Path('/app/test_reports/iteration3_accepted_bad_image.json').write_text(json.dumps({'id': doc['id'], 'photo_id': doc['photo_id'], 'format': kind}))
    assert response.status_code == 422, f'{kind} accepted, status={response.status_code}'