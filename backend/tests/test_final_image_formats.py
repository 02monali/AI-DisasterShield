"""Final decoded image acceptance and generated truncated PNG rejection through public APIs."""
# ruff: noqa: F401, F811
import io

import pytest
from PIL import Image
from test_disastershield_regression import api, auth, records


@pytest.mark.parametrize('kind,mime', [('PNG', 'image/png'), ('JPEG', 'image/jpeg'), ('WEBP', 'image/webp')])
def test_valid_decoded_image_roundtrip(auth, records, kind, mime):
    output = io.BytesIO()
    Image.new('RGB', (32, 32), '#884422').save(output, format=kind)
    data = output.getvalue()
    response = api(auth, 'citizen', 'POST', '/incidents', data={
        'disaster_type': 'Other', 'description': 'TEST_Iteration4 valid decoded image',
        'location_name': 'TEST_Iteration4 roundtrip', 'latitude': 18.52, 'longitude': 73.85, 'severity': 'Low'
    }, files={'photo': ('TEST_iteration4.' + kind.lower(), data, mime)})
    assert response.status_code == 201, response.text
    doc = response.json()
    records['incidents'].append(doc['id'])
    records['files'].append(doc['photo_id'])
    saved = api(auth, 'citizen', 'GET', '/incidents/' + doc['id'])
    assert saved.status_code == 200 and saved.json()['photo_id'] == doc['photo_id']
    downloaded = api(auth, 'citizen', 'GET', '/files/' + doc['photo_id'] + '/download')
    assert downloaded.status_code == 200 and downloaded.content == data
    assert downloaded.headers['Content-Type'].startswith(mime)


def test_generated_truncated_png_rejected(auth, records):
    output = io.BytesIO()
    Image.new('RGB', (32, 32), '#884422').save(output, format='PNG')
    response = api(auth, 'citizen', 'POST', '/incidents', data={
        'disaster_type': 'Other', 'description': 'TEST_Iteration4 generated truncated PNG',
        'location_name': 'TEST_Iteration4 invalid PNG', 'latitude': 18.52, 'longitude': 73.85, 'severity': 'Low'
    }, files={'photo': ('TEST_truncated.png', output.getvalue()[:-20], 'image/png')})
    if response.status_code == 201:
        doc = response.json()
        records['incidents'].append(doc['id'])
        records['files'].append(doc['photo_id'])
    assert response.status_code == 422, response.text
    assert 'valid JPG, PNG or WEBP' in response.json()['detail']