import unittest
from unittest import mock

from bugsplat import BugSplat
from bugsplat import bugsplat as bugsplat_module


class PostEnvironmentTest(unittest.TestCase):
    def test_post_sends_detected_environment(self):
        bugsplat = BugSplat('fred', 'my-python-crasher', '1.0.0')
        with mock.patch.object(bugsplat_module.requests, 'post') as post:
            post.return_value.status_code = 200
            bugsplat.post(Exception('BugSplat!'))

        environment = post.call_args.kwargs['data']['environment']
        self.assertEqual(environment, bugsplat_module.detect_environment())
        self.assertRegex(environment, r'^\S+ \d+\.\d+\.\d+ ')

    def test_detect_environment_formats_runtime_os_and_architecture(self):
        with mock.patch.multiple(
            bugsplat_module.platform,
            python_implementation=mock.Mock(return_value='CPython'),
            python_version=mock.Mock(return_value='3.12.1'),
            system=mock.Mock(return_value='Darwin'),
            mac_ver=mock.Mock(return_value=('15.2', ('', '', ''), 'arm64')),
            machine=mock.Mock(return_value='arm64'),
        ):
            self.assertEqual(bugsplat_module.detect_environment(), 'Python 3.12.1 macOS 15.2 arm64')

    def test_detect_environment_maps_windows_architecture(self):
        with mock.patch.multiple(
            bugsplat_module.platform,
            python_implementation=mock.Mock(return_value='CPython'),
            python_version=mock.Mock(return_value='3.12.1'),
            system=mock.Mock(return_value='Windows'),
            release=mock.Mock(return_value='11'),
            machine=mock.Mock(return_value='AMD64'),
        ):
            self.assertEqual(bugsplat_module.detect_environment(), 'Python 3.12.1 Windows 11 x64')

    def test_detect_environment_never_raises(self):
        with mock.patch.object(bugsplat_module.platform, 'python_version', side_effect=RuntimeError):
            self.assertEqual(bugsplat_module.detect_environment(), '')


if __name__ == '__main__':
    unittest.main()
