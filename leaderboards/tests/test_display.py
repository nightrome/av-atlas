import re
import subprocess
import unittest
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
SITE = LB / "site"


def read(name):
    return (SITE / name).read_text(encoding="utf-8")


class DisplayJsTests(unittest.TestCase):
    def test_node_tests_pass(self):
        script = LB / "tests" / "display.test.js"
        try:
            r = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
        except (FileNotFoundError, OSError):
            self.skipTest("node is not installed")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class PageWiringTests(unittest.TestCase):
    def test_helper_script_is_loaded_before_the_page_scripts(self):
        bench = read("benchmark.html")
        self.assertLess(bench.index("display.js"), bench.index("benchmark.js"))
        index = read("index.html")
        self.assertLess(index.index("display.js"), index.index("overview.js"))
        self.assertIn("LBDisplay", read("overview.js"))

    def test_the_overview_has_its_controls_and_keeps_the_choice_in_the_address(self):
        index, js = read("index.html"), read("overview.js")
        for ident in ('id="q"', 'id="areas"', 'id="by"', 'id="sort"', 'id="groups"', 'id="stats"'):
            self.assertIn(ident, index)
        for param in ("q", "area", "by", "sort"):
            self.assertIn("p.set('%s'" % param, js)
        self.assertIn("replaceState", js)

    def test_the_overview_header_counts_leaderboards_results_and_papers(self):
        js = read("overview.js")
        for word in ("'leaderboards'", "'results'", "'papers'"):
            self.assertIn(word, js)
        self.assertIn("index.papers", js)             # one number for the whole index, each paper once (build.py)

    def test_the_intro_does_not_split_public_leaderboards_and_the_search_box_may_grow(self):
        self.assertIn("public&nbsp;leaderboards", read("index.html"))
        css = read("leaderboards.css")
        self.assertNotIn("max-width: 62ch", css)
        self.assertRegex(css, r"\.ov-bar input\[type=search\] \{[^}]*flex: 1 1 250px[^}]*max-width: 460px")

    def test_the_board_page_has_a_header_with_a_description_and_a_reset_control(self):
        html, js = read("benchmark.html"), read("benchmark.js")
        for ident in ('id="mark"', 'id="desc"', 'id="sub"', 'id="reset"', 'id="filters-toggle"', 'id="bar-filters"'):
            self.assertIn(ident, html)
        self.assertIn("function summary(rows)", js)
        self.assertIn("Showing ", js)                 # "Showing 16 of 200 methods" when filters narrow the list
        self.assertIn("function resetAll()", js)

    def test_a_board_on_a_phone_hides_filters_and_secondary_columns(self):
        css = read("leaderboards.css")
        phone = css[css.index("@media (max-width: 640px)"):]
        self.assertIn(".bar-filters { display: none;", phone)
        for cls in ("c-date", "c-inputs", "c-source"):                     # date, inputs and sources, by class, so a missing column shifts nothing
            self.assertIn("table.lb ." + cls, phone)
        self.assertIn("NARROW", read("benchmark.js"))                      # a taller chart box on a phone

    def test_the_dataset_mark_does_not_reuse_the_source_badge_class(self):
        css = read("leaderboards.css")
        self.assertIn(".dsmark {", css)
        self.assertEqual(css.count("\n.mark {"), 1)                        # the source badge keeps its own rule

    def test_a_board_with_variants_has_a_switch_and_its_parts_are_hidden_from_the_overview(self):
        self.assertIn('id="variant-seg"', read("benchmark.html"))
        js = read("benchmark.js")
        self.assertIn("function setVariant(", js)
        self.assertIn("q.set('variant'", js)                       # the choice is kept in the address
        self.assertIn("filter(b => b.revealed)", read("overview.js"))      # build.py's reveal() leaves out a board that is part of another

    def test_the_table_header_and_the_cells_of_a_row_are_in_the_same_order(self):
        js = read("benchmark.js")
        shared = {"c-setup", "c-caveat", "c-date", "c-inputs"}
        head = js[js.index("function head(cols)"):js.index("defs.forEach")]
        header = [c for c in re.findall(r"cls: '(c-[a-z]+)'", head) if c in shared]
        body = js[js.index("tr.appendChild(mt);"):js.index("cols.forEach(m => {", js.index("tr.appendChild(mt);"))]
        # the Comment cell is made by commentCell(e), which gives it the class c-caveat
        cells = [c or "c-caveat" for c, _ in re.findall(r"class: '(c-[a-z]+)'|(commentCell\(e\))", body) if (c or "c-caveat") in shared]
        self.assertEqual(len(header), 4)
        self.assertEqual(header, ["c-setup", "c-caveat", "c-inputs", "c-date"])     # Variant, Comment, then Inputs before Date
        self.assertEqual(header, cells)                      # a swapped pair puts every value under the wrong heading

    def test_a_board_below_the_paper_threshold_is_kept_but_not_shown_on_the_overview(self):
        self.assertNotIn("MIN_ENTRIES", read("overview.js"))              # the number lives in build.py (MIN_PAPERS) only
        js = read("benchmark.js")
        self.assertIn("d.revealed === false", js)
        self.assertIn("noindex", js)
        self.assertNotIn("Not listed yet", js)                             # the page does not tell readers what is left out
        self.assertNotIn("unrevealed", read("benchmark.html"))

    def test_the_pages_never_mention_the_organisers(self):
        import json
        for name in ("index.html", "benchmark.html", "overview.js", "benchmark.js", "display.js", "leaderboards.css"):
            self.assertNotRegex(read(name), r"(?i)organi[sz]er", name)
        cfg = json.loads(read("../benchmarks.json"))
        shown = [b.get("description") or "" for b in cfg["benchmarks"]] + [json.dumps(v) for v in cfg["sources"].values()]
        for text in shown:
            self.assertNotRegex(text, r"(?i)organi[sz]er")

    def test_the_three_code_states_differ_in_colour_and_shape_and_other_repositories_are_listed(self):
        css, js = read("leaderboards.css"), read("benchmark.js")
        for kind in ("official", "unclear", "community"):
            self.assertIn("table.lb td a.codelink." + kind + " { color:", css)
        self.assertNotIn("opacity: .5", css[css.index("three states"):css.index("details.more-code")])      # not a faint copy of the other
        self.assertIn("outline", js)                                  # the community mark is an outline
        self.assertIn("function codeCell(e)", js)
        self.assertIn("details.more-code", css)
        self.assertIn(".more-list.up", css)                           # near the bottom of the scrolling table the list opens upward
        self.assertIn("classList.add('up')", js)
        self.assertIn("e.other_code", js)

    def test_the_paper_title_is_not_shown_under_a_method(self):
        js = read("benchmark.js")
        self.assertNotIn("nameNode('span', e.paper_title, 'paper')", js)
        self.assertIn("e.paper_title", js)                            # it is in the tooltip

    def test_the_variant_column_shows_the_setup_and_a_phone_gets_it_under_the_name(self):
        css, js = read("leaderboards.css"), read("benchmark.js")
        self.assertIn("setupInformative", js)
        self.assertIn("t: 'Variant'", js)
        self.assertIn("'c-setup'", js)
        self.assertIn("setup-inline", js)
        self.assertIn("table.lb .c-setup, table.lb .c-caveat { display: none; }", css)                 # hidden in the phone layout
        self.assertIn("e.setup", js)                                   # in the search, the CSV and the opened row

    def test_the_variants_control_is_a_labelled_menu_with_best_all_and_manual_selection(self):
        html, css, js = read("benchmark.html"), read("leaderboards.css"), read("benchmark.js")
        self.assertIn('id="variants-btn"', html)
        button = html[html.index('id="variants-btn"'):html.index('id="variants-pop"')]
        self.assertIn('<span class="lbl">Variants</span>', button)            # written out, not an icon nobody finds
        self.assertNotIn("<svg", button)
        self.assertNotIn("icononly", html + css)
        self.assertIn("'Variants: '", js)                                      # the setting shows on the button once it is not Best
        for label in ("'Best'", "'All'", "'Manual selection'"):
            self.assertIn(label, js)
        self.assertIn("vmode: 'best'", js)                                 # best is the default
        self.assertIn("pickVariants", js)
        self.assertIn("params.get('variants')", js)                          # "all" is kept in the address
        self.assertIn("morevar", js)                                       # "+n" next to a name opens the other variants

    def test_sources_that_differ_and_paper_only_results_are_filters_that_start_with_everything_shown(self):
        html, js = read("benchmark.html"), read("benchmark.js")
        self.assertNotIn("diff-btn", html)                                  # no longer a button that can only show the rows that differ
        self.assertNotIn("state.diff", js)
        self.assertIn("agreement: { label: 'Sources'", js)
        self.assertIn("differ: 'Sources differ'", js)
        self.assertIn("listing: { label: 'Leaderboard'", js)
        self.assertIn("paper: 'Paper only'", js)
        self.assertIn("extraFilters", js)                                   # switched on by the page itself, only where it says something
        self.assertIn("hasOfficialTest", js)                                # the official list matters on a board whose official source has test results
        self.assertIn("'Not on the leaderboard'", js)                    # a pill in the Caveat column, the row stays listed
        self.assertNotIn("hiddenByDefault", js[js.index("agreement: {"):js.index("// A board has an official list")])

    def test_paper_code_and_checks_share_one_menu_and_bare_submissions_start_out_of_the_list(self):
        css, js = read("leaderboards.css"), read("benchmark.js")
        self.assertIn("members: ['traceable', 'paper', 'code', 'checked', 'agreement', 'listing']", js)
        self.assertIn("label: 'Evidence'", js)                              # one dropdown with a section per filter
        self.assertIn("members: ['external_data', 'map_data', 'test_time', 'future_frames', 'privileged', 'extra_data']", js)
        self.assertIn("label: 'Protocol'", js)                              # external and map data, test-time tricks, future frames and the like in one
        self.assertIn("traceable: { label: 'Paper or code'", js)
        self.assertIn("hiddenByDefault: ['bare']", js)                       # no paper and no code: listed only when ticked
        self.assertIn("No paper and no code", js)
        self.assertIn(".pop.group", css)

    def test_the_plus_n_opens_the_other_variants_right_under_the_row(self):
        css, js = read("leaderboards.css"), read("benchmark.js")
        self.assertIn("vopen", js)
        self.assertIn("subRows", js)
        self.assertIn("'row' + (sub ? ' subrow' : '')", js)
        self.assertIn("Click to show them under this row", js)
        self.assertNotIn("showAllVariantsOf", js)                            # it no longer switches the whole table to a manual selection
        self.assertIn("tr.subrow", css)

    def test_the_overview_says_which_official_leaderboards_are_not_read_and_why(self):
        html = read("index.html")
        self.assertIn('id="not-included"', html)
        note = html[html.index('id="not-included"'):html.index("</details>")]
        for name in ("KITTI", "Waymo", "Kaggle", "WildDash", "Mapillary", "MOTChallenge"):
            self.assertIn(name, note)
        self.assertIn("forbid", note)                                        # the reason is given, in one place
        self.assertIn("technical reason", note)                              # the others in one short sentence, without a list of sites
        self.assertNotIn("Codabench", note)

    def test_every_badge_in_the_source_column_links_to_the_page_the_result_comes_from(self):
        css, js = read("leaderboards.css"), read("benchmark.js")
        self.assertIn("function sourceMark(sid, e)", js)
        self.assertIn("sm.appendChild(sourceMark(s.id, e))", js)                 # the Pa badge, the leaderboard badge, the aggregator badge
        self.assertIn("s.value_url", js)                                         # the page of the row, from the build
        self.assertIn("paperlink", css)
        for gone in ("c-paper", "paper-inline", "paperColumnInformative", "paperCell(", "paperLinkCell(", "icon: 'paper'"):
            self.assertNotIn(gone, js + css)                                     # no column of its own for the paper
        self.assertIn("results read from ' + (papers ?", js)               # the line under the title counts the papers

    def test_there_is_no_bold_footnote(self):
        self.assertNotIn("Bold: best in", read("benchmark.html") + read("benchmark.js"))

    def test_the_menu_stays_one_row_on_a_phone(self):
        css = read("leaderboards.css")
        phone = css[css.index("@media (max-width: 640px)"):]
        self.assertIn("body .topbar { flex-wrap: nowrap", phone)

    def test_chart_has_no_legend_line_and_no_mismatch_colour(self):
        js = read("benchmark.js")
        self.assertNotIn("by first release date", js)
        self.assertNotIn("Best so far", js)
        chart = js[js.index("function chart(rows)"):js.index("// ---- downloads")]
        self.assertNotIn("differs(", chart)  # sources disagreeing never colours a dot
        self.assertNotIn("#f59e0b", chart)

    def test_a_bold_number_is_the_best_of_its_column_and_nothing_is_coloured(self):
        css = read("leaderboards.css")
        rule = next(l for l in css.splitlines() if "td.best" in l)
        self.assertIn("font-weight: 700", rule)
        self.assertNotIn("color", rule)
        self.assertNotIn("th.sorted", css)  # the sorted column is shown by its arrow only
        self.assertNotRegex(css, r"tr\.row(?!:hover)[^{]*\{[^}]*background")  # no persistent row highlight
        self.assertIn("Best in this column", read("benchmark.js"))

    def test_code_is_an_icon_link_with_a_label(self):
        js = read("benchmark.js")
        self.assertNotIn("ext('Code'", js)
        self.assertIn("aria-label", js[js.index("function codeLink"):js.index("function mark(")])
        self.assertTrue(re.search(r"github\\?\.com", js))


if __name__ == "__main__":
    unittest.main()
