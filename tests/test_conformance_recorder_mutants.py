"""what the conformance recorder plays back over http, a redirect's headers,
a reply with no status or body, and a reply cut short mid body, held
exactly: each case here kills a mutant the recorder's own tests let
through."""
import json

import httpx
import pytest

from agentweft.conformance import checks

URL = checks.GATEWAY + "/messages"


def send(played, content=b"{}"):
    rec = checks.Recorder(played)
    with httpx.Client(transport=rec.http()) as client:
        r = client.post(URL, content=content)
    return rec, r


def cut(played):
    rec = checks.Recorder(played)
    got = []
    with httpx.Client(transport=rec.http()) as client:
        with client.stream("POST", URL, content=b"{}") as r:
            with pytest.raises(httpx.RemoteProtocolError) as e:
                for chunk in r.iter_raw():
                    got.append(chunk)
    return r, b"".join(got), str(e.value)


def test_a_body_sent_that_is_not_utf_8_is_recorded_with_a_stand_in():
    rec, _ = send({"status": 200, "body": "ok"}, content=b"a\xffb")
    assert rec.calls[0]["body"] == "a\ufffdb"


def test_a_reply_with_no_status_or_body_is_an_empty_200():
    _, r = send({})
    assert (r.status_code, r.text) == (200, "")


@pytest.mark.parametrize("status, moved", [
    (299, False), (300, True), (399, True), (400, False)])
def test_only_a_3xx_reply_points_elsewhere(status, moved):
    _, r = send({"status": status, "body": "x"})
    assert (r.headers.get("location") == checks.ELSEWHERE) is moved


def test_a_redirect_s_own_location_goes_and_its_other_headers_stay():
    _, r = send({"status": 302, "body": "x", "headers": {
        "Location": "https://there.example/", "Retry-After": "3"}})
    assert r.headers.get_list("location") == [checks.ELSEWHERE]
    assert r.headers["retry-after"] == "3"


def test_a_text_reply_keeps_the_fixture_s_headers():
    _, r = send({"status": 429, "body": "slow down",
                 "headers": {"retry-after": "7"}})
    assert (r.status_code, r.text, r.headers["retry-after"]) == (
        429, "slow down", "7")


def test_a_json_reply_cut_short_says_how_much_of_it_came():
    body = {"a": "bcdef"}
    data = json.dumps(body).encode("utf-8")
    r, got, said = cut({"status": 201, "body": body, "closed_after": 4,
                        "headers": {"x-id": "9"}})
    assert (r.status_code, got) == (201, data[:4])
    assert r.headers["content-type"] == "application/json"
    assert r.headers["content-length"] == str(len(data))
    assert r.headers["x-id"] == "9"
    assert said == ("peer closed connection without sending complete"
                    " message body (received 4 bytes, expected "
                    + str(len(data)) + ")")


def test_a_cut_past_the_end_counts_only_what_there_was():
    _, got, said = cut({"status": 200, "body": "abc", "closed_after": 9})
    assert got == b"abc"
    assert said.endswith("(received 3 bytes, expected 3)")


def test_a_text_reply_cut_short_is_sent_as_its_text_with_no_type_added():
    r, got, _ = cut({"status": 200, "body": "plain", "closed_after": 2})
    assert got == b"pl"
    assert "content-type" not in r.headers


def test_a_json_reply_keeps_the_type_its_fixture_gives():
    r, _, _ = cut({"status": 200, "body": {"a": 1}, "closed_after": 1,
                   "headers": {"Content-Type": "text/plain"}})
    assert r.headers.get_list("content-type") == ["text/plain"]


def test_a_reply_with_no_body_cut_at_once_sends_nothing():
    r, got, said = cut({"status": 200, "closed_after": 0})
    assert (got, r.headers["content-length"]) == (b"", "0")
    assert said.endswith("(received 0 bytes, expected 0)")
