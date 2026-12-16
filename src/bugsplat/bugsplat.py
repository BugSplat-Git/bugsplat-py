import io
import json
import os
import platform
import traceback
import logging
import zipfile
from os import PathLike
from pathlib import Path
from typing import List

import requests

# setup a basic logging config if one isn't already set
logging.basicConfig(level=logging.INFO)

_ARCHITECTURES = {
    'x86_64': 'x64',
    'amd64': 'x64',
    'arm64': 'arm64',
    'aarch64': 'arm64',
    'i386': 'x86',
    'i686': 'x86',
    'x86': 'x86',
}


def detect_environment() -> str:
    """Describe the Python runtime, OS and architecture, for example 'Python 3.12.1 macOS 15.2 arm64'."""
    try:
        implementation = platform.python_implementation()
        runtime = 'Python' if implementation == 'CPython' else implementation
        parts = [runtime, platform.python_version(), *_describe_os()]
        machine = platform.machine()
        if machine:
            parts.append(_ARCHITECTURES.get(machine.lower(), machine))
        return ' '.join(p for p in parts if p)[:255]
    except Exception:
        return ''


def _describe_os() -> List[str]:
    system = platform.system()
    if system == 'Darwin':
        return ['macOS', platform.mac_ver()[0]]
    if system == 'Windows':
        return ['Windows', platform.release()]
    if system == 'Linux':
        try:
            release = platform.freedesktop_os_release()
            return [release.get('NAME', 'Linux'), release.get('VERSION_ID', '')]
        except (AttributeError, OSError):
            return ['Linux']
    return [system, platform.release()]


class BugSplat:
    def __init__(self,
                 database: str,
                 application: str,
                 version: str,
                 logger: logging.Logger = None):
        self.database = database
        self.application = application
        self.version = version
        self.additional_file_paths = []
        self.app_key = ''
        self.description = ''
        self.email = ''
        self.user = ''
        self.logger = logger or logging.getLogger(__name__)
        self.environment = detect_environment()

    def set_default_additional_file_paths(self, additional_file_paths: List[PathLike]):
        self.additional_file_paths = additional_file_paths

    def set_default_app_key(self, key: str):
        self.app_key = key

    def set_default_description(self, description: str):
        self.description = description

    def set_default_email(self, email: str):
        self.email = email

    def set_default_user(self, user: str):
        self.user = user

    def post(self,
             ex: BaseException or str,
             additional_file_paths: List[PathLike] = None,
             app_key: str = '',
             description: str = '',
             email: str = '',
             user: str = ''):

        if not additional_file_paths:
            additional_file_paths = self.additional_file_paths

        self.logger.info('\nBugSplat caught an Unhandled Exception!\n')

        # TODO BG what if ex is not defined? Do we care?
        # https://stackoverflow.com/q/3702675/4272428
        callstack = self._convert_exception_to_json(ex)

        self.logger.info(f'About to post crash to database {self.database}...\n')

        url = f'https://{self.database}.bugsplat.com/post/py/'
        files = self._create_files_for_post(additional_file_paths)

        data = {
            'database': self.database,
            'appName': self.application,
            'appVersion': self.version,
            'appKey': app_key or self.app_key,
            'description': description or self.description,
            'exceptionMessage': str(ex),
            'email': email or self.email,
            'user': user or self.user,
            'callstack': callstack,
            'environment': self.environment
        }

        try:
            response = requests.post(url, files=files, data=data)

            if response.status_code != 200:
                raise Exception(
                    f'Status: {response.status_code} \n Message: {response.text}'
                )

            self.logger.info('Crash posted successfully!')
        except Exception as ex:
            self.logger.exception('Crash post failed!', exc_info=ex)

    def post_feedback(self,
                      group: str,
                      description: str = '',
                      email: str = '',
                      user: str = '',
                      app_key: str = '',
                      additional_file_paths: List[PathLike] = None):
        """Post user feedback to BugSplat using the presigned URL upload flow.

        Args:
            group: The category to file the feedback under (required), for example
                'Bug', 'Friction', 'Configuration', 'Idea' or 'UX (Menus)'. Put the
                specifics of one report in the description.
            description: Additional feedback context.
            email: Email of the user submitting feedback.
            user: Name or id of the user submitting feedback.
            app_key: Application key for support response page variation.
            additional_file_paths: List of file paths to attach alongside the feedback.
        """
        if not additional_file_paths:
            additional_file_paths = self.additional_file_paths

        if not group:
            self.logger.error('Error: group cannot be empty when posting feedback to BugSplat')
            return

        self.logger.info(f'About to post feedback to database {self.database}...\n')

        base_url = f'https://{self.database}.bugsplat.com'

        feedback_json = json.dumps({'group': group, 'description': description or self.description})
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('feedback.json', feedback_json)
            for file_path in additional_file_paths:
                if os.path.isfile(file_path):
                    zf.write(file_path, os.path.basename(file_path))
        zip_data = zip_buffer.getvalue()

        try:
            # Step 1: Get presigned upload URL
            get_url_params = {
                'database': self.database,
                'appName': self.application,
                'appVersion': self.version,
                'crashPostSize': len(zip_data)
            }
            get_url_response = requests.get(f'{base_url}/api/getCrashUploadUrl', params=get_url_params)
            get_url_response.raise_for_status()
            presigned_url = get_url_response.json()['url']

            # Step 2: Upload zip to S3
            put_response = requests.put(
                presigned_url,
                data=zip_data,
                headers={'Content-Type': 'application/zip'}
            )
            put_response.raise_for_status()
            etag = put_response.headers.get('ETag', '').strip('"')

            # Step 3: Commit the upload
            commit_data = {
                'database': self.database,
                'appName': self.application,
                'appVersion': self.version,
                'crashTypeId': '36',
                's3Key': presigned_url,
                'md5': etag,
                'description': description or self.description,
                'email': email or self.email,
                'user': user or self.user,
                'appKey': app_key or self.app_key,
            }
            commit_response = requests.post(f'{base_url}/api/commitS3CrashUpload', data=commit_data)
            commit_response.raise_for_status()

            self.logger.info('Feedback posted successfully!')
        except Exception as ex:
            self.logger.exception('Feedback post failed!', exc_info=ex)

    @staticmethod
    def _convert_exception_to_json(ex: BaseException):
        def frame_summary_to_dict(s: traceback.FrameSummary):
            return {
                'filename': s.filename,
                'line': s.line,
                'lineno': s.lineno,
                'locals': s.locals,
                'name': s.name
            }

        tb = traceback.TracebackException.from_exception(ex, capture_locals=True)

        return json.dumps([frame_summary_to_dict(t) for t in tb.stack])

    @staticmethod
    def _create_files_for_post(paths: List[PathLike]):
        files = {}

        for p in paths:
            name = Path(p).name
            files[name] = open(p, 'rb')

        return files
