from unittest import mock

import pytest

from toneget import api


def _resp(status, body=None, headers=None, text="BODY-WITH-TOKEN"):
    r = mock.Mock(status_code=status, headers=headers or {}, text=text)
    r.json.return_value = body
    return r


def test_workout_pages_follows_pg_total():
    session = mock.Mock()
    session.get.side_effect = [
        _resp(200, [{"id": "a"}, {"id": "b"}], {"pg-total": "3"}),
        _resp(200, [{"id": "c"}], {"pg-total": "3"}),
    ]
    client = api.TonalClient("tok", "u1", session=session)
    pages = list(client.workout_pages(limit=2))
    assert pages == [[{"id": "a"}, {"id": "b"}], [{"id": "c"}]]
    offsets = [c.kwargs["headers"]["pg-offset"] for c in session.get.call_args_list]
    assert offsets == ["0", "2"]


def test_workout_pages_from_offset():
    session = mock.Mock()
    session.get.side_effect = [_resp(200, [{"id": "y"}, {"id": "z"}], {"pg-total": "52"})]
    client = api.TonalClient("tok", "u1", session=session)
    assert list(client.workout_pages(limit=100, start_offset=50)) == [[{"id": "y"}, {"id": "z"}]]
    assert session.get.call_args.kwargs["headers"]["pg-offset"] == "50"


def test_client_error_has_status_not_body():
    session = mock.Mock()
    session.get.return_value = _resp(500)
    client = api.TonalClient("SECRET-ID-TOKEN", "u1", session=session)
    with pytest.raises(api.TonalAPIError) as exc:
        client.strength_history()
    assert "500" in str(exc.value)
    assert "BODY-WITH-TOKEN" not in str(exc.value) and "SECRET-ID-TOKEN" not in str(exc.value)


def test_movements_list():
    session = mock.Mock()
    session.get.return_value = _resp(200, [{"id": "m1", "name": "Row"}])
    client = api.TonalClient("tok", "u1", session=session)
    assert client.movements() == [{"id": "m1", "name": "Row"}]
    assert session.get.call_args.args[0].endswith("/v6/movements")


def test_movement_404_is_none_and_disabled_endpoint_skips(monkeypatch):
    session = mock.Mock()
    session.get.return_value = _resp(404)
    client = api.TonalClient("tok", "u1", session=session)
    assert client.movement("m1") is None
    monkeypatch.setattr(api, "MOVEMENT_ENDPOINT", None)
    session.get.reset_mock()
    assert client.movement("m1") is None
    session.get.assert_not_called()
