import hashlib
import io
import shutil
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from iga_browser import updates


def release(tag, payload=b"MZinstaller"):
    return {
        "tag_name": tag,
        "assets": [{
            "name": updates.WINDOWS_SETUP,
            "browser_download_url": f"{updates.RELEASES}/download/{tag}/{updates.WINDOWS_SETUP}",
            "digest": f"sha256:{hashlib.sha256(payload).hexdigest()}",
            "size": len(payload),
        }],
    }


class UpdatesTests(unittest.TestCase):
    def test_manual_windows_check_confirms_a_stale_website_feed_with_github(self):
        with patch.object(updates, "read_feed", side_effect=[
            [release("v0.1.0-preview.11")], [release("v0.1.0-preview.12")],
        ]) as feed:
            tag, _asset = updates.check("v0.1.0-preview.11", windows=True, verify_if_current=True)
        self.assertEqual(tag, "v0.1.0-preview.12")
        self.assertEqual([call.args[0] for call in feed.call_args_list], [updates.WINDOWS_FEED, updates.FEED])

    def test_windows_offers_latest_newer_published_compatible_release(self):
        candidate = release("v0.1.0-preview.3")
        draft = dict(release("v0.1.0-preview.5"), draft=True)
        no_installer = dict(release("v0.1.0-preview.4"), assets=[])
        self.assertEqual(updates.latest([candidate, draft, no_installer], "v0.1.0-preview.2", windows=True),
                         ("v0.1.0-preview.3", updates.windows_asset(candidate)))
        self.assertIsNone(updates.latest([candidate], "v0.1.0-preview.3", windows=True))

    def test_incomplete_windows_install_can_offer_the_same_release_without_downgrading(self):
        current = release(updates.CURRENT)
        older = release("v0.1.0-preview.1")
        newer = release("v9.0.0")
        with patch.object(updates, "read_feed", return_value=[older, current]):
            self.assertIsNone(updates.check(windows=True))
            self.assertEqual(updates.check(windows=True, allow_repair=True),
                             (updates.CURRENT, updates.windows_asset(current)))
        self.assertIsNone(updates.latest([older], windows=True, allow_repair=True))
        self.assertIsNone(updates.latest([current], allow_repair=True))
        self.assertEqual(updates.latest([current, newer], windows=True, allow_repair=True)[0], "v9.0.0")

    def test_staged_current_installer_can_be_reused_only_for_repair(self):
        payload = b"MZinstaller"
        asset = updates.windows_asset(release(updates.CURRENT, payload))
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with patch.object(updates, "urlopen", return_value=io.BytesIO(payload)):
                updates.stage_update(folder, updates.CURRENT, asset)
            self.assertIsNone(updates.pending_update(folder))
            self.assertEqual(updates.pending_update(folder, allow_repair=True),
                             (updates.CURRENT, asset[1], len(payload)))
            (folder / updates.WINDOWS_SETUP).write_bytes(b"MZ")
            self.assertIsNone(updates.pending_update(folder, allow_repair=True))

    def test_windows_rejects_assets_from_other_repositories(self):
        candidate = release("v0.1.0-preview.3")
        candidate["assets"][0]["browser_download_url"] = "https://example.org/install.exe"
        self.assertIsNone(updates.windows_asset(candidate))

    def test_windows_uses_the_website_feed_before_the_github_api(self):
        candidate = release("v0.1.0-preview.3")
        with patch.object(updates, "read_feed", side_effect=[OSError("offline"), [candidate]]) as feed:
            self.assertEqual(updates.check("v0.1.0-preview.2", windows=True),
                             ("v0.1.0-preview.3", updates.windows_asset(candidate)))
        self.assertEqual([call.args[0] for call in feed.call_args_list], [updates.WINDOWS_FEED, updates.FEED])

    def test_download_accepts_only_matching_windows_executable(self):
        payload = b"MZinstaller"
        asset = updates.windows_asset(release("v0.1.0-preview.3", payload))
        progress = Mock()
        with patch.object(updates, "urlopen", return_value=io.BytesIO(payload)):
            path = updates.download_setup(asset, progress=progress)
            self.addCleanup(shutil.rmtree, path.parent)
            self.assertEqual(path.read_bytes(), payload)
            self.assertEqual([call.args for call in progress.call_args_list],
                             [(0, len(payload)), (len(payload), len(payload))])
        with patch.object(updates, "urlopen", return_value=io.BytesIO(b"MZincorrect")):
            with self.assertRaisesRegex(ValueError, "digest"):
                updates.download_setup(asset)
        with patch.object(updates, "urlopen", return_value=io.BytesIO(payload + b"too long")):
            with self.assertRaisesRegex(ValueError, "size"):
                updates.download_setup(asset)

    def test_verified_download_can_be_applied_after_a_later_close(self):
        tag = "v9.0.0"
        payload = b"MZinstaller"
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            asset = updates.windows_asset(release(tag, payload))
            with patch.object(updates, "urlopen", return_value=io.BytesIO(payload)):
                updates.stage_update(folder, tag, asset)
            self.assertEqual(updates.pending_update(folder), (tag, asset[1], len(payload)))
            self.assertEqual((folder / updates.WINDOWS_SETUP).read_bytes(), payload)
            (folder / updates.WINDOWS_SETUP).write_bytes(b"MZ")
            self.assertIsNone(updates.pending_update(folder))

    def test_hidden_old_session_does_not_claim_a_window_is_open(self):
        from iga_browser import desktop
        process = Mock(pid=123)
        process.poll.return_value = None
        with patch.object(desktop.sys, "platform", "win32"), patch.object(desktop, "process_has_visible_window", return_value=False):
            self.assertTrue(desktop.session_blocks_update(process, 0, now=119))
            self.assertFalse(desktop.session_blocks_update(process, 0, now=121))
        with patch.object(desktop.sys, "platform", "win32"), patch.object(desktop, "process_has_visible_window", return_value=True):
            self.assertTrue(desktop.session_blocks_update(process, 0, now=121))
        process.poll.return_value = 0
        self.assertFalse(desktop.session_blocks_update(process, 0, now=121))

    def test_failure_messages_do_not_expose_arbitrary_exception_text(self):
        self.assertIn("did not close", updates.update_failure_message({"detail": "IGA_BROWSER_EXIT_TIMEOUT"}))
        self.assertIn("another iga", updates.update_failure_message({"detail": "IGA_OTHER_INSTANCES"}).lower())
        self.assertIn("checksum", updates.update_failure_message({"detail": "IGA_INVALID_HASH"}).lower())
        self.assertIn("code 5", updates.update_failure_message({"detail": "IGA_SETUP_EXIT_5"}))
        self.assertNotIn("sensitive-path", updates.update_failure_message({"detail": "sensitive-path"}))

    def test_install_result_opens_release_notes_once(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            preferences = Mock()
            preferences.value.return_value = updates.CURRENT
            report = folder / "update-result.json"
            report.write_text(f'{{"ok":true,"tag":"{updates.CURRENT}"}}', encoding="utf-8-sig")
            self.assertEqual(updates.release_notice(preferences, folder), "updated")
            self.assertIsNone(updates.release_notice(preferences, folder))
            report.write_text('{"ok":false,"tag":"v9.0.0"}', encoding="utf-8-sig")
            self.assertEqual(updates.release_notice(preferences, folder), "failed")
            self.assertIsNone(updates.release_notice(preferences, folder))


    def test_relaunch_marker_is_consumed_and_log_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            preferences = Mock()
            preferences.value.return_value = updates.CURRENT
            report = folder / "update-result.json"
            report.write_text(f'{{"ok":true,"tag":"{updates.CURRENT}"}}', encoding="utf-8-sig")
            with patch.dict("os.environ", {"IGA_UPDATE_RESTART_TAG": updates.CURRENT}) as environment:
                self.assertEqual(updates.release_notice(preferences, folder), "updated")
                self.assertNotIn("IGA_UPDATE_RESTART_TAG", environment)
            lines = updates.read_update_log(folder)
            self.assertIn("Setup installed IGA", lines[0])
            self.assertIn("The updater relaunched IGA", lines[1])
            for index in range(updates.UPDATE_LOG_LINES + 1):
                updates.log_update(folder, f"Event {index}")
            lines = updates.read_update_log(folder)
            self.assertEqual(len(lines), updates.UPDATE_LOG_LINES)
            self.assertTrue(lines[0].endswith("Event 1"))
