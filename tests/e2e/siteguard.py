"""Which folders build_site.py may empty. Pure checks: this module never deletes or writes anything."""
import os

MARK = ".chess-pro-test-site"   # build_site.py writes this into every folder it builds; only such a folder is ever emptied


def refusal(out, root):
    """Why OUT_DIR must not be used, or None if it may be. root is the project folder.

    Refused: the project itself, any folder that contains it (the home folder, /), the published docs/ folder, a file,
    and any folder that has files in it but no MARK (it was not made by build_site.py)."""
    real, root = os.path.realpath(out), os.path.realpath(root)
    if real == root or root.startswith(real.rstrip(os.sep) + os.sep) or real == os.path.join(root, "docs"):
        return "that is the project, a folder that holds it, or the published site. Use a new folder such as /tmp/site."
    if os.path.isfile(real):
        return "it is a file."
    if os.path.isdir(real) and os.listdir(real) and not os.path.exists(os.path.join(real, MARK)):
        return "it is not empty and was not made by this script. Use a new or empty folder."
    return None
