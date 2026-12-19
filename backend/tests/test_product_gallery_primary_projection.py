"""Two ordinary seller photo uploads must preserve the first published primary."""
from io import BytesIO

from google.cloud.firestore_v1._helpers import decode_value
from werkzeug.datastructures import MultiDict

from app.services import media_service
from test_variant_image_projection import BUSINESS, HEADERS, PRODUCTS, REVISION, own_shop


FIRST = {'url': 'https://example.test/gallery-first.png', 'path': 'fixture-gallery-first', 'type': 'image'}
SECOND = {'url': 'https://example.test/gallery-second.png', 'path': 'fixture-gallery-second', 'type': 'image'}


def upload(app, product_id, count=1):
    files = MultiDict([('files', (BytesIO(b'\x89PNG\r\n\x1a\nfixture'), f'gallery-{i}.png'))
                       for i in range(count)])
    return app.test_client().post(f'{PRODUCTS}/{product_id}/media', headers=HEADERS, data=files)


def emulate_gallery_array_union(store):
    # The fake Firestore transport already handles normal fields, transaction
    # versions and retries, but not append_missing_elements on a list.
    api = store.client._firestore_api_internal
    existing_commit = api.commit.side_effect

    def transport(request, **kwargs):
        result = existing_commit(request, **kwargs)
        for write in request['writes']:
            name = write.update.name
            if not name:
                continue
            path = name.split('/documents/', 1)[1]
            for transform in write.update_transforms:
                if transform.field_path != 'media':
                    continue
                assert transform._pb.WhichOneof('transform_type') == 'append_missing_elements'
                current = store.documents[path].setdefault('media', [])
                for value in transform.append_missing_elements.values:
                    item = decode_value(value, store.client)
                    if item not in current:
                        current.append(item)
        return result

    api.commit.side_effect = transport


def test_two_current_authorized_gallery_uploads_keep_first_published_primary(own_shop, monkeypatch):
    app, store, product = own_shop
    pid = product['id']
    path = f'{BUSINESS}/products/{pid}'
    assert store.documents[path]['media'] == []
    emulate_gallery_array_union(store)
    seen = []

    def storage(*_args):
        seen.append(True)
        if len(seen) == 2:
            return FIRST
        nested = upload(app, pid)
        assert nested.status_code == 201, nested.get_json()
        assert store.documents[path]['primaryMediaPath'] == FIRST['path']
        assert store.documents[path]['media'] == [FIRST]
        return SECOND

    monkeypatch.setattr(media_service, 'upload_to_cloudinary', storage)
    prior_revision = store.versions.get(REVISION, 0)
    answer = upload(app, pid)
    assert answer.status_code == 201, answer.get_json()
    assert seen == [True, True] and store.versions[REVISION] == prior_revision + 2
    assert store.documents[path]['media'] == [FIRST, SECOND]
    assert store.documents[path]['primaryMediaPath'] == FIRST['path']
    assert answer.get_json()['product']['primaryMediaPath'] == FIRST['path']


def test_gallery_retry_keeps_current_primary_and_never_reuploads(own_shop, monkeypatch):
    app, store, product = own_shop
    pid = product['id']
    path = f'{BUSINESS}/products/{pid}'
    emulate_gallery_array_union(store)
    seen = []

    def storage(*_args):
        seen.append('storage-once')
        if len(seen) == 1:
            # The legitimate competing first upload commits before the outer
            # append. It changes the product snapshot read by that transaction.
            def competing(_store):
                assert upload(app, pid).status_code == 201
            store.before_commit = competing
            return SECOND
        return FIRST

    monkeypatch.setattr(media_service, 'upload_to_cloudinary', storage)
    attempts = store.attempts
    outer = upload(app, pid)
    assert outer.status_code == 201
    assert store.attempts == attempts + 3
    assert seen == ['storage-once','storage-once']
    assert store.documents[path]['media'] == [FIRST, SECOND]
    assert store.documents[path]['primaryMediaPath'] == FIRST['path']


def test_full_gallery_is_a_clear_validation_error_before_any_storage_call(own_shop, monkeypatch):
    app, store, product = own_shop
    pid = product['id']
    path = f'{BUSINESS}/products/{pid}'
    before = {**store.documents[path], 'media': [
        {**FIRST, 'path': f'fixture-existing-{i}'} for i in range(12)
    ], 'primaryMediaPath': 'fixture-existing-0'}
    store.put(path, before)
    def never_upload(*_args):
        raise AssertionError('A full gallery does not authorize another storage upload')
    monkeypatch.setattr(media_service, 'upload_to_cloudinary', never_upload)
    result = upload(app, pid)
    assert result.status_code == 422
    assert result.get_json()['error']['code'] == 'too_many_media_files'
    assert store.documents[path] == before
