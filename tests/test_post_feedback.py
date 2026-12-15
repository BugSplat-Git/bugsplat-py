import io
import json
import unittest
import zipfile
from unittest import mock

from bugsplat import BugSplat
from bugsplat import bugsplat as bugsplat_module


class PostFeedbackTest(unittest.TestCase):
    def setUp(self):
        self.bugsplat = BugSplat('fred', 'my-python-crasher', '1.0.0')

    def _post_feedback(self, *args, **kwargs):
        with mock.patch.object(bugsplat_module.requests, 'get') as get, \
                mock.patch.object(bugsplat_module.requests, 'put') as put, \
                mock.patch.object(bugsplat_module.requests, 'post') as post:
            get.return_value.json.return_value = {'url': 'https://example.com/upload'}
            put.return_value.headers = {'ETag': '"abc"'}
            self.bugsplat.post_feedback(*args, **kwargs)
        return get, put, post

    def test_sends_group_in_feedback_json(self):
        _, put, post = self._post_feedback('Bug', description='The export button does nothing')

        with zipfile.ZipFile(io.BytesIO(put.call_args.kwargs['data'])) as zf:
            feedback = json.loads(zf.read('feedback.json'))
        self.assertEqual(feedback, {'group': 'Bug', 'description': 'The export button does nothing'})
        self.assertEqual(post.call_args.kwargs['data']['crashTypeId'], '36')

    def test_accepts_group_keyword(self):
        _, put, _ = self._post_feedback(group='Friction')

        with zipfile.ZipFile(io.BytesIO(put.call_args.kwargs['data'])) as zf:
            self.assertEqual(json.loads(zf.read('feedback.json'))['group'], 'Friction')

    def test_requires_group(self):
        with self.assertRaises(TypeError):
            self.bugsplat.post_feedback()

    def test_rejects_title_keyword(self):
        with self.assertRaises(TypeError):
            self.bugsplat.post_feedback(title='Bug')

    def test_does_not_post_empty_group(self):
        get, put, post = self._post_feedback('')

        get.assert_not_called()
        put.assert_not_called()
        post.assert_not_called()


if __name__ == '__main__':
    unittest.main()
