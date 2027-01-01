import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from javpurifier.core.models import CustomRule, Options, normalize_custom_rules  # noqa: E402
from javpurifier.core.rules import rename_entry, validate_target_name  # noqa: E402


def rn(name, is_dir=False, **options):
    opts = Options(**options) if options else Options()
    return rename_entry(name, opts, [], is_dir=is_dir)


class RuleEngineTests(unittest.TestCase):
    def test_basic_code_normalisation(self):
        self.assertEqual(rn("SSIS00123.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("ssis-123.MP4").target, "SSIS-123.MP4")
        self.assertEqual(rn("Abp00001.mp4").target, "ABP-001.mp4")
        self.assertEqual(rn("MIDE00099.mp4").target, "MIDE-099.mp4")
        self.assertEqual(rn("T28-123.mp4").target, "T28-123.mp4")

    def test_idempotent_for_canonical_names(self):
        for name in (
            "SSIS-123.mp4",
            "ABP-001.mp4",
            "SSIS-123.part2.mp4",
            "SSIS-123-cd1.mp4",
            "SSIS-123.part2-cd1.mp4",
            "SSIS-123.chs.srt",
            "SSIS-123-1.srt",
        ):
            outcome = rn(name)
            self.assertEqual(outcome.target, name, name)

    def test_download_prefix_cleaning(self):
        self.assertEqual(rn("hhd800.com@SSIS00123.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("www.98T.la@SSIS00123.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("user@example.com@SSIS00123.mp4").target, "SSIS-123.mp4")
        kept = rn("hhd800.com@SSIS00123.mp4", clean_prefix=False)
        # With the option off the code is still found after the prefix and the
        # canonical code replaces the whole name for primary video files.
        self.assertEqual(kept.target, "SSIS-123.mp4")

    def test_title_is_dropped_for_primary_media_only(self):
        self.assertEqual(rn("SSIS00123 中文字幕 1080p.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("hhd800.com@SSIS00123.chs.srt").target, "SSIS-123.chs.srt")
        self.assertEqual(rn("SSIS00123-中文.srt").target, "SSIS-123-中文.srt")
        self.assertEqual(rn("[SSIS-123].chs.srt").target, "SSIS-123.chs.srt")
        self.assertEqual(rn("SSIS00123 (1).srt").target, "SSIS-123-1.srt")

    def test_part_and_cd_markers(self):
        self.assertEqual(rn("hhd800.com@SSIS00123.part2.mp4").target, "SSIS-123.part2.mp4")
        self.assertEqual(rn("SSIS00123_001_002.mp4").target, "SSIS-123-cd1.mp4")
        self.assertEqual(rn("SSIS00123.part2_001_002.mp4").target, "SSIS-123.part2-cd1.mp4")
        self.assertEqual(rn("SSIS00123 Part.03.mp4").target, "SSIS-123.part3.mp4")
        self.assertEqual(rn("SSIS00123-cd01.mp4").target, "SSIS-123-cd1.mp4")
        # A folder name is treated like primary media.
        self.assertEqual(rn("SSIS00123 女优名 extra", is_dir=True).target, "SSIS-123")

    def test_fc2_ppv_codes(self):
        self.assertEqual(rn("FC2-PPV-1234567.mp4").target, "FC2-PPV-1234567.mp4")
        self.assertEqual(rn("fc2ppv1234567.mp4").target, "FC2-PPV-1234567.mp4")
        self.assertEqual(rn("FC2-1234567 女优名.mp4").target, "FC2-PPV-1234567.mp4")
        self.assertEqual(rn("FC2 PPV 1234567 女优名.mp4").target, "FC2-PPV-1234567.mp4")
        self.assertEqual(rn("FC2 PPV 1234567.chs.srt").target, "FC2-PPV-1234567.chs.srt")
        self.assertEqual(rn("FC2-PPV-1234567.mp4").target, "FC2-PPV-1234567.mp4")
        self.assertEqual(rn("FC2-PPV-1234567", is_dir=True).target, "FC2-PPV-1234567")

    def test_hhb_and_decoration_cleanup(self):
        self.assertEqual(rn("SSIS00123hhb.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("myfile_hhb-junk.mp4").target, "myfile.mp4")
        self.assertEqual(rn("SSIS00123_8K.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("My Video (2024) 1080p.mp4").target, "My Video.mp4")
        self.assertEqual(rn("random (1).mp4", clean_decorations=False).target, "random (1).mp4")

    def test_noise_tokens_are_not_mistaken_for_codes(self):
        for name in ("FHD1080.mp4", "UHD2160.mp4", "x264.mp4", "h265.mp4", "MP4.mp4", "S01E01.mkv"):
            self.assertEqual(rn(name).target, name, name)

    def test_fallback_never_creates_empty_names(self):
        for name in ("hhb.mp4", "part2.mp4", "cd1.mp4", ".mp4", "random.part02.mp4"):
            outcome = rn(name)
            self.assertTrue(outcome.target, name)
            self.assertNotEqual(outcome.target, ".mp4")

    def test_padding_option(self):
        self.assertEqual(rn("ABP001.mp4", pad_digits=True).target, "ABP-001.mp4")
        self.assertEqual(rn("ABP001.mp4", pad_digits=False).target, "ABP-1.mp4")
        self.assertEqual(rn("ABP1234.mp4", pad_digits=True).target, "ABP-1234.mp4")

    def test_invalid_characters_are_removed(self):
        outcome = rn('SSIS00123<>:"|?*.mp4')
        self.assertEqual(outcome.target, "SSIS-123.mp4")

    def test_custom_rules_are_ordered_and_idempotent(self):
        rules = [
            CustomRule("prefix", "FAV-"),
            CustomRule("replace", "FAV-", "TOP-"),
            CustomRule("suffix", "-HD"),
        ]
        outcome = rename_entry("SSIS00123.mp4", Options(), rules)
        self.assertEqual(outcome.target, "TOP-SSIS-123-HD.mp4")
        again = rename_entry(outcome.target, Options(), rules)
        # "FAV-" is no longer present after the first run, so TOPSIS is stable.
        self.assertEqual(again.target, "TOP-SSIS-123-HD.mp4")

        rules2 = [CustomRule("prefix", "FAV-"), CustomRule("suffix", "-HD")]
        first = rename_entry("SSIS00123.mp4", Options(), rules2)
        second = rename_entry(first.target, Options(), rules2)
        self.assertEqual(first.target, "FAV-SSIS-123-HD.mp4")
        self.assertEqual(second.target, first.target)

    def test_legacy_rule_normalisation(self):
        rules = normalize_custom_rules(
            [["PREFIX", "A-"], ["SUFFIX", ".B"], ["foo", "bar"], ("x", "y"), {"kind": "prefix", "find": "A-"}]
        )
        self.assertEqual([rule.kind for rule in rules], ["prefix", "suffix", "replace", "replace"])
        self.assertEqual(rules[0].find, "A-")
        self.assertEqual(rules[2].replace, "bar")
        self.assertEqual(rules[3].find, "x")

    def test_validate_target_name(self):
        self.assertIsNone(validate_target_name("SSIS-123.mp4"))
        self.assertEqual(validate_target_name("").code, "empty")
        self.assertEqual(validate_target_name("a/b.mp4").code, "invalid_chars")
        self.assertEqual(validate_target_name("name.").code, "trailing")
        self.assertEqual(validate_target_name("CON.mp4").code, "reserved")
        self.assertEqual(validate_target_name("a" * 256 + ".mp4").code, "too_long")

    def test_unicode_and_spaces(self):
        self.assertEqual(rn("SSIS00123 中文字幕.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("SSIS00123　中文字幕.mp4").target, "SSIS-123.mp4")
        self.assertEqual(rn("   SSIS00123.mp4").target, "SSIS-123.mp4")


if __name__ == "__main__":
    unittest.main()
