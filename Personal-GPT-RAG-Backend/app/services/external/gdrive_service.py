"""
Google Drive service – downloads files from a shared Drive folder.
Traverses: root_folder / language_folder / format_folder / files
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path
from typing import Generator

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

import structlog

logger = structlog.get_logger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]

# Map folder names to language codes
LANGUAGE_FOLDER_MAP: dict[str, str] = {
    "english": "en",
    "urdu": "ur",
    "arabic": "ar",
    "arabic - urdu": "ar_ur",
    "arabic-urdu": "ar_ur",
    "farsi": "fa",
    "farsi - urdu": "fa_ur",
    "persian": "fa",
    "roman urdu": "roman_ur",
    "roman-urdu": "roman_ur",
    "hindi": "hi",
    "tamil": "ta",
    "gujarati": "gu",
    "unknown": "unknown",
}

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".epub", ".mobi", ".doc", ".docx"}


class DriveFile:
    """Represents a file discovered in Google Drive."""

    def __init__(
        self,
        file_id: str,
        name: str,
        mime_type: str,
        language: str,
        format_folder: str,
        size: int = 0,
    ):
        self.file_id = file_id
        self.name = name
        self.mime_type = mime_type
        self.language = language
        self.format_folder = format_folder
        self.size = size

    @property
    def extension(self) -> str:
        return Path(self.name).suffix.lower()


class GoogleDriveService:
    """Connects to Google Drive and lists/downloads files from the knowledge base folder."""

    def __init__(self, credentials_path: str, root_folder_id: str):
        self._credentials_path = credentials_path
        self._root_folder_id = root_folder_id
        self._service = None

    def connect(self) -> None:
        """Authenticate and build the Drive service."""
        creds = service_account.Credentials.from_service_account_file(
            self._credentials_path, scopes=SCOPES
        )
        self._service = build("drive", "v3", credentials=creds)
        logger.info("gdrive_connected")

    def _list_folder(self, folder_id: str) -> list[dict]:
        """List all items in a folder."""
        items = []
        page_token = None

        while True:
            response = (
                self._service.files()
                .list(
                    q=f"'{folder_id}' in parents and trashed = false",
                    spaces="drive",
                    fields="nextPageToken, files(id, name, mimeType, size)",
                    pageToken=page_token,
                    pageSize=1000,
                )
                .execute()
            )
            items.extend(response.get("files", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                break

        return items

    def list_all_files(self) -> list[DriveFile]:
        """
        Traverse: root / language_folder / format_folder / files
        Returns all supported files with language metadata.
        """
        if not self._service:
            self.connect()

        all_files: list[DriveFile] = []

        # Level 1: language folders
        language_folders = self._list_folder(self._root_folder_id)

        for lang_folder in language_folders:
            if lang_folder["mimeType"] != "application/vnd.google-apps.folder":
                continue

            folder_name = lang_folder["name"].lower().strip()
            language_code = LANGUAGE_FOLDER_MAP.get(folder_name, "unknown")

            logger.info(
                "scanning_language_folder",
                folder=lang_folder["name"],
                language=language_code,
            )

            # Level 2: format folders (pdf, epub, etc.)
            format_folders = self._list_folder(lang_folder["id"])

            for fmt_folder in format_folders:
                if fmt_folder["mimeType"] != "application/vnd.google-apps.folder":
                    # Could be a file directly in language folder
                    ext = Path(fmt_folder["name"]).suffix.lower()
                    if ext in SUPPORTED_EXTENSIONS:
                        all_files.append(
                            DriveFile(
                                file_id=fmt_folder["id"],
                                name=fmt_folder["name"],
                                mime_type=fmt_folder["mimeType"],
                                language=language_code,
                                format_folder="",
                                size=int(fmt_folder.get("size", 0)),
                            )
                        )
                    continue

                # Level 3: actual files
                files_in_format = self._list_folder(fmt_folder["id"])

                for file_item in files_in_format:
                    if file_item["mimeType"] == "application/vnd.google-apps.folder":
                        continue

                    ext = Path(file_item["name"]).suffix.lower()
                    if ext not in SUPPORTED_EXTENSIONS:
                        logger.debug("skipping_unsupported", file=file_item["name"])
                        continue

                    all_files.append(
                        DriveFile(
                            file_id=file_item["id"],
                            name=file_item["name"],
                            mime_type=file_item["mimeType"],
                            language=language_code,
                            format_folder=fmt_folder["name"].lower(),
                            size=int(file_item.get("size", 0)),
                        )
                    )

        logger.info("gdrive_scan_complete", total_files=len(all_files))
        return all_files

    def download_file(self, file_id: str, dest_path: Path) -> Path:
        """Download a single file from Drive to local disk."""
        if not self._service:
            self.connect()

        request = self._service.files().get_media(fileId=file_id)
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        with open(dest_path, "wb") as f:
            downloader = MediaIoBaseDownload(f, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()

        logger.info("file_downloaded", file_id=file_id, path=str(dest_path))
        return dest_path

    def download_to_temp(self, drive_file: DriveFile) -> Path:
        """Download a file to a temporary location, preserving extension."""
        ext = drive_file.extension
        tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
        tmp.close()
        return self.download_file(drive_file.file_id, Path(tmp.name))
