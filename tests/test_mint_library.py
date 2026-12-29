import io
import json
import sys
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mint_library as library

ANSWER = {
    "match": "named", "total": 2, "namedTotal": 1,
    "models": [
        {"name": "Oak", "pageUrl": "https://mint.gg/free-3d-models/oak", "madeBy": "Kenney", "style": "low-poly", "triangles": 90,
         "glbBytes": 1000, "dimensionsMeters": [1, 1.9, 1], "downloadUrl": "https://mint.gg/free-3d-models/download/oak.glb"},
        {"name": "Elm", "pageUrl": "https://mint.gg/free-3d-models/elm", "madeBy": "Mint", "style": "realistic", "triangles": 20000},
    ],
}


class Response(io.BytesIO):
    def __init__(self, body, length=None):
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body) if length is None else length)}


def error(code, body=b""):
    return HTTPError("https://mint.gg/x", code, "no", Message(), io.BytesIO(body))


def opened(result):
    return patch.object(library._opener, "open", side_effect=result if isinstance(result, Exception) else None, return_value=None if isinstance(result, Exception) else result)


class Search(unittest.TestCase):
    def test_models_and_makers(self):
        with opened(Response(json.dumps(ANSWER).encode())) as call:
            found = library.search("  oak   tree ", style="low-poly", max_triangles="5000.0", limit=3.0)
        url = call.call_args.args[0].full_url
        self.assertIn("q=oak+tree", url)
        self.assertIn("limit=3", url)
        self.assertIn("style=low-poly", url)
        self.assertIn("max_triangles=5000", url)
        self.assertEqual([m["slug"] for m in found["models"]], ["oak", "elm"])
        self.assertEqual([m["ai_generated"] for m in found["models"]], [False, True])
        self.assertEqual((found["match"], found["named_total"], found["total"]), ("named", 1, 2))

    def test_empty_values_mean_defaults(self):
        with opened(Response(json.dumps({"match": "none", "models": []}).encode())) as call:
            self.assertEqual(library.search("zzz", style="", max_triangles="", limit=None)["models"], [])
        self.assertTrue(call.call_args.args[0].full_url.endswith("?q=zzz&limit=6"))

    def test_refuses_bad_input_without_a_request(self):
        with opened(Response(b"")) as call:
            for kwargs in ({"query": " "}, {"query": "a", "style": "cartoon"}, {"query": "a", "limit": 13}, {"query": "a", "limit": 1.5}, {"query": "a", "max_triangles": "many"}):
                with self.subTest(kwargs), self.assertRaises(library.LibraryError):
                    library.search(**kwargs)
        call.assert_not_called()

    def test_errors_are_sentences(self):
        for result, words in ((error(429), "busy"), (error(503), "503"), (error(400, b'{"error": "Keep q short."}'), "Keep q short."), (TimeoutError(), "reached"), (Response(b"<html>"), "cannot read")):
            with self.subTest(words), opened(result), self.assertRaisesRegex(library.LibraryError, words):
                library.search("oak")


class File(unittest.TestCase):
    def test_glb(self):
        with opened(Response(b"glTF1234")) as call:
            self.assertEqual(library.model_file("oak"), b"glTF1234")
        self.assertEqual(call.call_args.args[0].full_url, "https://mint.gg/free-3d-models/download/oak.glb")

    def test_slug_is_a_safe_file_name(self):
        with opened(Response(b"glTF")) as call:
            for slug in ("", None, "../secret", "a/b", "a\\b", "c:a", "a?b=c", "https://example.com/x", "a" * 201, "-a", "a--b", "Oak", "a.glb", "a\0"):
                with self.subTest(slug=slug), self.assertRaises(library.LibraryError):
                    library.model_file(slug)
        call.assert_not_called()

    def test_large_missing_and_other_content(self):
        for result, words in ((Response(b"glTF", length=library.MAX_FILE_BYTES + 1), "150 MB"), (error(404), "no such model"), (Response(b"<!doctype html>"), "GLB")):
            with self.subTest(words), opened(result), self.assertRaisesRegex(library.LibraryError, words):
                library.model_file("oak")

    def test_a_missing_picture_is_not_an_error(self):
        with opened(error(404)):
            self.assertIsNone(library.preview_picture("oak"))
        with opened(Response(b"RIFF")):
            self.assertEqual(library.preview_picture("oak"), b"RIFF")

    def test_redirects_stay_with_mint(self):
        handler, request = library._SameHosts(), Request("https://mint.gg/free-3d-models/download/oak.glb")
        self.assertIsNotNone(handler.redirect_request(request, None, 307, "", Message(), "https://cdn.mint.gg/a"))
        for url in ("https://example.com/a", "http://mint.gg/a", "https://mint.gg.example.com/a", "https://mint.gg:8443/a"):
            with self.subTest(url), self.assertRaises(library.LibraryError):
                handler.redirect_request(request, None, 307, "", Message(), url)


if __name__ == "__main__":
    unittest.main()
