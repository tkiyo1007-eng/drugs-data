import unittest
from pathlib import Path


class UpdateWorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = (
            Path(__file__).resolve().parents[1] / ".github" / "workflows" / "update_drugs.yml"
        ).read_text(encoding="utf-8")

    def test_manufacturer_drift_audit_is_read_only_and_nonblocking(self):
        start = self.workflow.index('メーカー表記の原表との差を確認（自動変更しない）')
        end = self.workflow.index('薬価の空欄をマスタから補完', start)
        step = self.workflow[start:end]
        self.assertIn('audit_manufacturer_drift.py --csv drugs_app_ready.csv --xlsx supply_latest.xlsx', step)
        self.assertIn('continue-on-error: true', step)
        self.assertNotIn('git add', step)

    def test_validated_core_and_pages_are_published_before_optional_enrichment(self):
        supply_validation = self.workflow.index("公開前の供給CSV品質検査")
        item_pages = self.workflow.index("品目別SEOページを最新の厚労省データで生成")
        daily_pages = self.workflow.index("日別の供給変更ページを生成")
        core_publish = self.workflow.index("検証済み厚労省コアデータと対応ページを先に公開")
        reconcile = self.workflow.index("前回の補足情報を最新CSVへ整合")
        optional_refresh = self.workflow.index("メーカー補足情報を一時領域で取得・検証")
        self.assertLess(supply_validation, item_pages)
        self.assertLess(reconcile, core_publish)
        self.assertLess(item_pages, core_publish)
        self.assertLess(daily_pages, core_publish)
        direct_publish = self.workflow.index("検証済み供給データのPages公開を直接起動")
        self.assertLess(core_publish, direct_publish)
        self.assertLess(direct_publish, optional_refresh)

    def test_preflight_compares_with_same_snapshot_as_change_log(self):
        snapshot = self.workflow.index("cp drugs_app_ready.csv /tmp/prev_drugs.csv")
        check = self.workflow.index("validate_supply_data.py --csv drugs_app_ready.csv --previous-csv /tmp/prev_drugs.csv")
        changes = self.workflow.index("build_status_changes.py diff /tmp/prev_drugs.csv drugs_app_ready.csv")
        self.assertLess(snapshot, check)
        self.assertLess(check, changes)

    def test_listing_history_is_optional_and_generated_after_validation(self):
        changes = self.workflow.index("build_status_changes.py diff")
        new = self.workflow.index("if ! python3 scripts/build_listing_history.py")
        stage = self.workflow.index("git add drugs_app_ready.csv")
        self.assertLess(changes, new)
        self.assertLess(new, stage)
        self.assertIn("::warning::初回掲載日", self.workflow[new:stage])

    def test_optional_refresh_explicitly_uses_last_known_good_fallback(self):
        self.assertIn("scripts/update_maker_enrichment.py", self.workflow)
        self.assertIn("--fallback-to-previous", self.workflow)
        self.assertNotIn(
            "python3 scripts/fetch_maker_announcements.py drugs_app_ready.csv",
            self.workflow,
        )

    def test_hourly_state_independent_after_import_preview(self):
        start = self.workflow.index("取込直後のメーカー案内を実行概要に表示")
        end = self.workflow.index("販売中止案内をYJコード別ライフサイクルへ変換")
        self.assertLess(self.workflow.index("id: maker_refresh"), start)
        self.assertLess(start, end)
        step = self.workflow[start:end]
        self.assertIn("if: steps.maker_refresh.outputs.updated == 'true'", step)
        self.assertIn("continue-on-error: true", step)
        self.assertIn("python3 scripts/review_daily_maker_cache.py --after-import", step)
        for forbidden in ("git add", "actions/cache", "daily.json", "MAKER_REVIEWED_IDS", "fetch_"):
            self.assertNotIn(forbidden, step)

    def test_fallback_skips_all_downstream_manufacturer_derived_steps(self):
        self.assertIn("id: maker_refresh", self.workflow)
        condition = "if: steps.maker_refresh.outputs.updated == 'true'"
        self.assertGreaterEqual(self.workflow.count(condition), 3)
        for step in (
            "販売中止案内をYJコード別ライフサイクルへ変換",
            "メーカー補足情報を含めて品目別SEOページを再生成",
            "メーカー補足情報を含めて話題のページを再生成",
            "案内文PDFから包装単位を抽出",
        ):
            position = self.workflow.index(step)
            condition_position = self.workflow.index(condition, position)
            self.assertLess(condition_position - position, 180)

    def test_both_pushes_retry_after_rebase(self):
        self.assertEqual(self.workflow.count("for push_attempt in 1 2 3 4 5"), 2)
        self.assertEqual(self.workflow.count("git pull --rebase origin main"), 2)

    def test_direct_publication_requires_validated_core_to_have_been_pushed(self):
        core = self.workflow.split("id: push_core", 1)[1].split("id: maker_refresh", 1)[0]
        self.assertIn("if git push; then", core)
        self.assertIn('echo "pushed=true" >> "$GITHUB_OUTPUT"', core)
        publish = self.workflow.split("name: 検証済み供給データのPages公開を直接起動", 1)[1].split("id: maker_refresh", 1)[0]
        self.assertIn("success()", publish)
        self.assertIn("github.ref == 'refs/heads/main'", publish)
        self.assertNotIn("inputs.recovery_source != ''", publish)
        self.assertIn("steps.push_core.outputs.pushed == 'true'", publish)
        self.assertIn("gh workflow run deploy_pages.yml --ref main", publish)
        self.assertIn("supply_import=true", publish)
        self.assertIn("actions: write", self.workflow)

    def test_recovery_rechecks_after_main_ingestion_and_pages_runs(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/recover_supply_release.yml"
        text = workflow.read_text(encoding="utf-8")
        self.assertIn("workflows: ['毎日データ更新', 'Deploy GitHub Pages']", text)
        self.assertIn("types: [completed]", text)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", text)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", text)

    def test_core_commit_contains_csv_version_and_core_generated_pages(self):
        start = self.workflow.index("検証済み厚労省コアデータと対応ページを先に公開")
        end = self.workflow.index("メーカー補足情報を一時領域で取得・検証")
        core_step = self.workflow[start:end]
        for artifact in (
            "drugs_app_ready.csv",
            "version.json",
            "status_changes.json",
            "listing_history.json",
            "items sitemap-items.xml",
            "updates sitemap-updates.xml",
            "supply_discrepancies.json",
        ):
            with self.subTest(artifact=artifact):
                self.assertIn(artifact, core_step)

    def test_discrepancies_are_built_before_both_publications(self):
        first_build = self.workflow.index("厚労省区分とメーカー案内の差異を判定")
        core_publish = self.workflow.index("検証済み厚労省コアデータと対応ページを先に公開")
        refresh = self.workflow.index("メーカー補足情報を一時領域で取得・検証")
        second_build = self.workflow.index("最新メーカー案内で供給情報差異を再判定")
        refreshed_item_pages = self.workflow.index("メーカー補足情報を含めて品目別SEOページを再生成")
        enrichment_publish = self.workflow.index("検証済みメーカー補足情報を追加公開")
        self.assertLess(first_build, core_publish)
        self.assertLess(refresh, second_build)
        self.assertLess(second_build, refreshed_item_pages)
        self.assertLess(refreshed_item_pages, enrichment_publish)
        self.assertLess(second_build, enrichment_publish)
        self.assertEqual(self.workflow.count("scripts/validate_supply_discrepancies.py"), 2)

    def test_refreshed_item_pages_are_in_the_enrichment_commit(self):
        start = self.workflow.index("検証済みメーカー補足情報を追加公開")
        enrichment_step = self.workflow[start:]
        self.assertIn("items sitemap-items.xml", enrichment_step)

    def test_lifecycle_build_uses_the_refreshed_announcement_history(self):
        start = self.workflow.index("販売中止案内をYJコード別ライフサイクルへ変換")
        end = self.workflow.index("最新メーカー案内で供給情報差異を再判定")
        lifecycle_step = self.workflow[start:end]
        self.assertIn("--events maker_announcement_events.json", lifecycle_step)

    def test_bare_release_outlook_dash_is_normalized_to_the_canonical_category(self):
        self.assertIn('kaijo = s(r[14]) or "エ. －"', self.workflow)
        self.assertIn('if kaijo == "－": kaijo = "エ. －"', self.workflow)


if __name__ == "__main__":
    unittest.main()
