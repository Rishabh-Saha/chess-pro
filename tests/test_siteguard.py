"""Review finding 2: the browser-test site builder must never empty a folder it did not make."""
import os, subprocess, sys, tempfile, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tests", "e2e"))
import siteguard


class SiteGuard(unittest.TestCase):
    def test_the_project_the_published_site_and_their_parents_are_refused(self):
        for p in (ROOT, os.path.join(ROOT, "docs"), os.path.join(ROOT, "docs", "."), os.path.dirname(ROOT), "/"):
            self.assertIsNotNone(siteguard.refusal(p, ROOT), p)

    def test_a_file_is_refused(self):
        self.assertIsNotNone(siteguard.refusal(os.path.join(ROOT, "README.md"), ROOT))

    def test_a_link_to_docs_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            link = os.path.join(d, "site")
            os.symlink(os.path.join(ROOT, "docs"), link)
            self.assertIsNotNone(siteguard.refusal(link, ROOT))

    def test_a_folder_with_other_files_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "keep.txt"), "w").close()
            self.assertIsNotNone(siteguard.refusal(d, ROOT))

    def test_new_empty_and_own_folders_are_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(siteguard.refusal(d, ROOT), "empty")
            self.assertIsNone(siteguard.refusal(os.path.join(d, "new"), ROOT), "does not exist yet")
            open(os.path.join(d, siteguard.MARK), "w").close()
            open(os.path.join(d, "index.html"), "w").close()
            self.assertIsNone(siteguard.refusal(d, ROOT), "built by the script before")

    def test_the_script_leaves_a_foreign_folder_alone(self):
        with tempfile.TemporaryDirectory() as d:
            keep = os.path.join(d, "keep.txt")
            with open(keep, "w") as f:
                f.write("mine")
            r = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "e2e", "build_site.py"), d], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("refusing", r.stderr)
            with open(keep) as f:
                self.assertEqual(f.read(), "mine")


if __name__ == "__main__":
    unittest.main()
