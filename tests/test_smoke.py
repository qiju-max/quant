import csv
import shutil
import tempfile
import unittest
from pathlib import Path

from quant_agent.agent import QuantResearchAgent
from quant_agent.data_audit import audit_data_store
import quant_agent.data_sources as data_sources
from quant_agent.data_sources import _baostock_code, _feature_csv_coverage, _iso_date, _plain_symbol, _ts_code
from quant_agent.data_sources import _latest_financial_row, _load_financial_point_in_time_rows, _load_index_membership_flags
from quant_agent.data_sources import _load_daily_basic_by_date, _load_industry_map_sw, build_enriched_daily_data
from quant_agent.evaluation import evaluate_strategy, rank_oos_strategies, rank_stress_strategies
from quant_agent.memory import read_jsonl
from quant_agent.models import DailyBar
from quant_agent.strategy import EXTENDED_FACTORS, FACTOR_UNIVERSE, INDEX_FACTORS, _compute_factor_score, _factor_combo
from quant_agent.universe import build_universe, load_universe_symbols
from scripts.generate_sample_data import main as generate_sample_data


class SmokeTest(unittest.TestCase):
    def test_agent_records_iterations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_cwd = Path.cwd()
            try:
                import os

                os.chdir(root)
                generate_sample_data()
                agent = QuantResearchAgent(data_dir=Path("data/daily"), experiment_dir=Path("experiments"))
                agent.run(3)
                self.assertTrue(Path("experiments/state.json").exists())
                self.assertEqual(len(Path("experiments/results.jsonl").read_text(encoding="utf-8").strip().splitlines()), 3)
                report = evaluate_strategy(data_dir=Path("data/daily"), experiment_dir=Path("experiments"), portfolio_size=3)
                self.assertEqual([split["name"] for split in report["splits"]], ["train", "validation", "test"])
                ranked = rank_oos_strategies(
                    data_dir=Path("data/daily"),
                    experiment_dir=Path("experiments"),
                    portfolio_size=3,
                    limit=2,
                    candidate_pool=3,
                )
                self.assertLessEqual(len(ranked["ranked"]), 2)
                self.assertIn("oos_score", ranked["ranked"][0])
                self.assertEqual(len(ranked["ranked_all"]), 3)
                self.assertTrue(Path("experiments/evaluations/split_cache").exists())
                previous_rank_path = Path("experiments/previous_oos.json")
                previous_rank_path.write_text(__import__("json").dumps(ranked), encoding="utf-8")
                reused_ranked = rank_oos_strategies(
                    data_dir=Path("data/daily"),
                    experiment_dir=Path("experiments"),
                    portfolio_size=3,
                    limit=2,
                    candidate_pool=3,
                    previous_rank_path=previous_rank_path,
                )
                self.assertEqual(reused_ranked["previous_rank_path"], str(previous_rank_path))
                self.assertEqual(reused_ranked["reused_previous_count"], 3)
                self.assertEqual(
                    [row["fingerprint"] for row in reused_ranked["ranked"]],
                    [row["fingerprint"] for row in ranked["ranked"]],
                )
                rows = list(read_jsonl(Path("experiments/results.jsonl")))
                included_fingerprint = rows[-1]["fingerprint"]
                included_ranked = rank_oos_strategies(
                    data_dir=Path("data/daily"),
                    experiment_dir=Path("experiments"),
                    portfolio_size=3,
                    limit=3,
                    candidate_pool=1,
                    include_fingerprints=[included_fingerprint],
                )
                self.assertIn(included_fingerprint, included_ranked["included_fingerprints"])
                self.assertIn(
                    included_fingerprint,
                    {row["fingerprint"] for row in included_ranked["ranked"]},
                )
                stress_ranked = rank_stress_strategies(
                    data_dir=Path("data/daily"),
                    experiment_dir=Path("experiments"),
                    stress_start_date="2023-01-01",
                    stress_end_date="2023-12-31",
                    portfolio_size=3,
                    limit=2,
                    candidate_pool=1,
                    include_fingerprints=[included_fingerprint],
                )
                self.assertEqual(stress_ranked["stress_start_date"], "2023-01-01")
                self.assertIn("stress_score", stress_ranked["ranked"][0])
                self.assertIn("stress", stress_ranked["ranked"][0])
                cached_oos_path = Path("experiments/cached_oos.json")
                cached_oos_path.write_text(__import__("json").dumps(ranked), encoding="utf-8")
                cached_stress_ranked = rank_stress_strategies(
                    data_dir=Path("data/daily"),
                    experiment_dir=Path("experiments"),
                    stress_start_date="2023-01-01",
                    stress_end_date="2023-12-31",
                    portfolio_size=3,
                    limit=2,
                    candidate_pool=1,
                    oos_rank_path=cached_oos_path,
                )
                self.assertEqual(cached_stress_ranked["oos_rank_path"], str(cached_oos_path))
                self.assertIn("stress_score", cached_stress_ranked["ranked"][0])
                cached_fingerprints = {row["fingerprint"] for row in ranked["ranked"]}
                missing_cached_fingerprint = next(
                    row["fingerprint"] for row in rows if row["fingerprint"] not in cached_fingerprints
                )
                cached_stress_with_include = rank_stress_strategies(
                    data_dir=Path("data/daily"),
                    experiment_dir=Path("experiments"),
                    stress_start_date="2023-01-01",
                    stress_end_date="2023-12-31",
                    portfolio_size=3,
                    limit=3,
                    candidate_pool=1,
                    include_fingerprints=[missing_cached_fingerprint],
                    oos_rank_path=cached_oos_path,
                )
                self.assertIn(missing_cached_fingerprint, cached_stress_with_include["included_fingerprints"])
                self.assertIn(
                    missing_cached_fingerprint,
                    {row["fingerprint"] for row in cached_stress_with_include["ranked"]},
                )
                Path("data/stock_basic.csv").write_text(
                    "symbol,ts_code,name,market,list_date\n"
                    "000001,000001.SZ,平安银行,主板,1991-04-03\n"
                    "000002,000002.SZ,*ST示例,主板,1991-01-29\n"
                    "600000,600000.SH,浦发银行,主板,1999-11-10\n"
                    "600519,600519.SH,贵州茅台,主板,2001-08-27\n"
                    "300750,300750.SZ,宁德时代,创业板,2018-06-11\n",
                    encoding="utf-8",
                )
                universe = build_universe(
                    data_dir=Path("data/daily"),
                    output_path=Path("data/universe.csv"),
                    metadata_path=Path("data/stock_basic.csv"),
                    min_trading_days=250,
                    as_of_date="2023-12-31",
                )
                self.assertEqual(universe.selected, 4)
                self.assertNotIn("000002", load_universe_symbols(Path("data/universe.csv")))
                offline_universe = build_universe(
                    data_dir=Path("data/daily"),
                    output_path=Path("data/offline_universe.csv"),
                    metadata_path=Path("data/missing_stock_basic.csv"),
                    min_trading_days=250,
                    offline=True,
                )
                self.assertEqual(offline_universe.selected, 5)
                benchmark_agent = QuantResearchAgent(
                    data_dir=Path("data/daily"),
                    experiment_dir=Path("benchmark_experiments"),
                    benchmark_path=Path("data/daily/000001.csv"),
                )
                benchmark_agent.run(1)
                latest = Path("benchmark_experiments/results.jsonl").read_text(encoding="utf-8").strip()
                self.assertIn("excess_annualized_return", latest)
            finally:
                os.chdir(old_cwd)
                shutil.rmtree(root, ignore_errors=True)

    def test_symbol_and_date_helpers(self):
        import quant_agent.cli  # noqa: F401

        self.assertEqual(_plain_symbol("000001.SZ"), "000001")
        self.assertEqual(_plain_symbol("sh600519"), "600519")
        self.assertEqual(_plain_symbol("sh.600519"), "600519")
        self.assertEqual(_ts_code("600519"), "600519.SH")
        self.assertEqual(_ts_code("300750"), "300750.SZ")
        self.assertEqual(_baostock_code("600519"), "sh.600519")
        self.assertEqual(_baostock_code("000001.SZ"), "sz.000001")
        self.assertEqual(_iso_date("20260621"), "2026-06-21")

    def test_feature_csv_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "feature.csv"
            path.write_text(
                "date,value\n2024-01-03,2\n2024-01-02,1\n",
                encoding="utf-8",
            )
            self.assertEqual(
                _feature_csv_coverage(path, "date"),
                {"rows": 2, "start_date": "2024-01-02", "end_date": "2024-01-03"},
            )

    def test_low_valuation_and_turnover_score_higher(self):
        bars = [
            DailyBar("2024-01-02", 10, 11, 9, 10, 1000, turnover=0.5, pe_ttm=10, pb_mrq=1, ps_ttm=2, pcf_ncf_ttm=8),
            DailyBar("2024-01-03", 10, 11, 9, 10, 1000, turnover=8.0, pe_ttm=80, pb_mrq=12, ps_ttm=25, pcf_ncf_ttm=80),
        ]
        for factor_name in ("turnover_low", "value_pe", "value_pb", "value_ps", "cashflow_value"):
            scores = _compute_factor_score({"name": factor_name, "window": 1}, bars)
            self.assertIsNotNone(scores[0])
            self.assertIsNotNone(scores[1])
            self.assertGreater(scores[0], scores[1], factor_name)
            self.assertGreater(scores[0], 0, factor_name)

    def test_factor_combo_explores_enriched_factors(self):
        import random

        enriched = {"turnover_low", "value_pe", "value_pb", "value_ps", "cashflow_value", "amount_liquidity", "illiquidity_low", "profitability_composite"}
        specs = [_factor_combo(random.Random(seed)) for seed in range(1, 5)]
        self.assertTrue(
            any(enriched & {factor["name"] for factor in spec.params["factors"]} for spec in specs)
        )

    def test_factor_universe_counts_include_extended_factors(self):
        self.assertEqual(len(FACTOR_UNIVERSE), 32)
        self.assertEqual(len(EXTENDED_FACTORS), 12)
        self.assertEqual(len(INDEX_FACTORS), 3)
        self.assertIn("amount_liquidity", FACTOR_UNIVERSE)
        self.assertIn("quality_growth_combo", FACTOR_UNIVERSE)

    def test_range_contraction_scores_tighter_ranges_higher(self):
        calm = [
            DailyBar(f"2024-01-{day:02d}", 10, 10.1, 9.9, 10, 1000)
            for day in range(1, 16)
        ]
        wide = [
            DailyBar(f"2024-01-{day:02d}", 10, 12, 8, 10, 1000)
            for day in range(1, 16)
        ]
        calm_score = _compute_factor_score({"name": "range_contraction", "window": 10}, calm)[-1]
        wide_score = _compute_factor_score({"name": "range_contraction", "window": 10}, wide)[-1]
        self.assertGreater(calm_score, wide_score)

    def test_extended_liquidity_and_risk_factors(self):
        liquid = []
        illiquid = []
        for day in range(1, 21):
            liquid.append(
                DailyBar(
                    f"2024-01-{day:02d}",
                    10,
                    10.2,
                    9.9,
                    10 + day * 0.01,
                    1000,
                    amount=1_000_000_000,
                    turnover=1.0,
                    pct_chg=0.1,
                )
            )
            illiquid.append(
                DailyBar(
                    f"2024-01-{day:02d}",
                    10,
                    11.5,
                    8.5,
                    10 + (-1) ** day * 0.4,
                    1000,
                    amount=10_000_000,
                    turnover=1.0 + day * 0.3,
                    pct_chg=5.0,
                )
            )

        for factor_name in ("amount_liquidity", "illiquidity_low", "turnover_stability", "downside_volatility_low"):
            liquid_score = _compute_factor_score({"name": factor_name, "window": 10}, liquid)[-1]
            illiquid_score = _compute_factor_score({"name": factor_name, "window": 10}, illiquid)[-1]
            self.assertIsNotNone(liquid_score, factor_name)
            self.assertIsNotNone(illiquid_score, factor_name)
            self.assertGreater(liquid_score, illiquid_score, factor_name)

    def test_extended_financial_composite_factors(self):
        strong = [
            DailyBar(
                f"2024-01-{day:02d}",
                10,
                11,
                9,
                10,
                1000,
                roe_avg=0.25,
                np_margin=0.22,
                gp_margin=0.45,
                yoy_ni=0.40,
                cfo_to_np=1.2,
            )
            for day in range(1, 6)
        ]
        weak = [
            DailyBar(
                f"2024-01-{day:02d}",
                10,
                11,
                9,
                10,
                1000,
                roe_avg=0.03,
                np_margin=0.02,
                gp_margin=0.05,
                yoy_ni=-0.20,
                cfo_to_np=0.2,
            )
            for day in range(1, 6)
        ]

        for factor_name in ("profitability_composite", "quality_growth_combo"):
            strong_score = _compute_factor_score({"name": factor_name, "window": 1}, strong)[-1]
            weak_score = _compute_factor_score({"name": factor_name, "window": 1}, weak)[-1]
            self.assertIsNotNone(strong_score, factor_name)
            self.assertIsNotNone(weak_score, factor_name)
            self.assertGreater(strong_score, weak_score, factor_name)

    def test_index_membership_flags_and_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "000300.SH.csv").write_text(
                "index_code,symbol,name\n000300.SH,000001,平安银行\n",
                encoding="utf-8",
            )
            (root / "000905.SH.csv").write_text(
                "index_code,symbol,name\n000905.SH,000002,万科A\n",
                encoding="utf-8",
            )
            (root / "000852.CSI.csv").write_text(
                "日期,指数代码,成分券代码,成分券名称\n2026-06-22,000852,000003,示例\n",
                encoding="utf-8",
            )
            flags = _load_index_membership_flags(root)
            self.assertEqual(flags["000001"]["is_hs300"], 1)
            self.assertEqual(flags["000002"]["is_zz500"], 1)
            self.assertEqual(flags["000003"]["is_zz1000"], 1)

        bars = [
            DailyBar("2024-01-02", 10, 11, 9, 10, 1000, is_hs300=1),
            DailyBar("2024-01-03", 10, 11, 9, 10, 1000, is_hs300=0),
        ]
        scores = _compute_factor_score({"name": "index_hs300", "window": 1}, bars)
        self.assertGreater(scores[0], scores[1])

    def test_financial_point_in_time_features(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "profit").mkdir()
            (root / "growth").mkdir()
            (root / "balance").mkdir()
            (root / "cash_flow").mkdir()
            (root / "operation").mkdir()
            (root / "profit" / "000001.csv").write_text(
                "pubDate,statDate,roeAvg,npMargin,gpMargin\n2024-04-30,2024-03-31,0.1,0.2,0.3\n2025-04-30,2025-03-31,0.2,0.3,0.4\n",
                encoding="utf-8",
            )
            (root / "growth" / "000001.csv").write_text(
                "pubDate,statDate,YOYNI\n2024-04-30,2024-03-31,0.5\n",
                encoding="utf-8",
            )
            rows = _load_financial_point_in_time_rows(root, "000001")
            self.assertEqual(_latest_financial_row(rows, "2024-04-29"), {})
            self.assertEqual(_latest_financial_row(rows, "2024-04-30")["roeAvg"], "0.1")
            self.assertEqual(_latest_financial_row(rows, "2024-04-30")["statDate"], "2024-03-31")
            self.assertEqual(_latest_financial_row(rows, "2025-05-01")["roeAvg"], "0.2")

        bars = [
            DailyBar("2024-01-02", 10, 11, 9, 10, 1000, roe_avg=0.2),
            DailyBar("2024-01-03", 10, 11, 9, 10, 1000, roe_avg=0.05),
        ]
        scores = _compute_factor_score({"name": "quality_roe", "window": 1}, bars)
        self.assertGreater(scores[0], scores[1])

    def test_daily_basic_and_industry_loaders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "000001.csv").write_text(
                "ts_code,trade_date,total_mv,circ_mv\nsz.000001,20240102,100.0,80.0\nsz.000001,20240103,110.0,90.0\n",
                encoding="utf-8",
            )
            data = _load_daily_basic_by_date(root, "000001")
            self.assertEqual(data["2024-01-02"]["total_mv"], "100.0")
            self.assertEqual(data["2024-01-03"]["circ_mv"], "90.0")
            self.assertEqual(_load_daily_basic_by_date(root, "999999"), {})

            industry_root = Path(tmp) / "industry"
            industry_root.mkdir()
            (industry_root / "industry_map_sw.csv").write_text(
                "symbol,ts_code,name,industry_l1_sw,industry_code_sw\n000001,000001.SZ,平安银行,银行,801780\n000002,000002.SZ,万科A,房地产,801180\n",
                encoding="utf-8",
            )
            mapping = _load_industry_map_sw(industry_root)
            self.assertEqual(mapping["000001"]["industry_l1"], "银行")
            self.assertEqual(mapping["000001"]["industry_code_l1"], "801780")
            self.assertEqual(mapping["000002"]["industry_l1"], "房地产")

    def test_build_enriched_daily_includes_total_mv_industry_financial(self):
        """End-to-end: build_enriched_daily_data merges daily_basic + industry + financial."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            price_dir = root / "price"
            ext_dir = root / "ext"
            limits_dir = root / "limits"
            basic_dir = root / "basic"
            industry_dir = root / "industry"
            financial_dir = root / "financial"
            output_dir = root / "enriched"
            for d in (price_dir, ext_dir, limits_dir, basic_dir, industry_dir, output_dir, financial_dir):
                d.mkdir()
            for sub in ("profit", "growth", "balance", "cash_flow", "operation"):
                (financial_dir / sub).mkdir()

            # Price: 2 trading days
            (price_dir / "000001.csv").write_text(
                "date,open,high,low,close,volume,amount\n"
                "2024-01-02,10,11,9,10,1000,10000\n"
                "2024-01-03,10,11,9,11,1000,11000\n",
                encoding="utf-8",
            )
            # daily_ext: nothing extra needed
            (ext_dir / "000001.csv").write_text("date\n2024-01-02\n2024-01-03\n", encoding="utf-8")
            # limits: empty
            (limits_dir / "000001.csv").write_text("date\n2024-01-02\n2024-01-03\n", encoding="utf-8")
            # daily_basic: provides total_mv/circ_mv per trade_date
            (basic_dir / "000001.csv").write_text(
                "ts_code,trade_date,total_mv,circ_mv\n"
                "sz.000001,2024-01-02,100.5,80.5\n"
                "sz.000001,2024-01-03,110.0,90.0\n",
                encoding="utf-8",
            )
            # industry: static mapping
            (industry_dir / "industry_map_sw.csv").write_text(
                "symbol,ts_code,name,industry_l1_sw,industry_code_sw\n000001,000001.SZ,平安银行,银行,801780\n",
                encoding="utf-8",
            )
            # financial: one quarterly report published 2024-04-30
            (financial_dir / "profit" / "000001.csv").write_text(
                "pubDate,statDate,roeAvg,npMargin,gpMargin\n2024-04-30,2024-03-31,0.1,0.2,0.3\n",
                encoding="utf-8",
            )

            result = build_enriched_daily_data(
                price_dir=price_dir,
                daily_ext_dir=ext_dir,
                limits_dir=limits_dir,
                output_dir=output_dir,
                financial_dir=financial_dir,
                daily_basic_dir=basic_dir,
                industry_dir=industry_dir,
            )
            self.assertEqual(result["succeeded"], 1)
            enriched_path = output_dir / "000001.csv"
            self.assertTrue(enriched_path.exists())
            with enriched_path.open(encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["total_mv"], "100.5")
            self.assertEqual(rows[0]["circ_mv"], "80.5")
            self.assertEqual(rows[0]["industry_l1"], "银行")
            self.assertEqual(rows[0]["industry_code_l1"], "801780")
            # Trade dates are before the 2024-04-30 pubDate, so no financial yet
            self.assertEqual(rows[0]["financial_pub_date"], "")
            self.assertEqual(rows[0]["financial_report_date"], "")
            self.assertEqual(rows[1]["total_mv"], "110.0")
            self.assertEqual(rows[1]["circ_mv"], "90.0")

            # Verify the loader can read these fields back
            from quant_agent.data import load_daily_csv
            bars = load_daily_csv(enriched_path)
            self.assertEqual(bars[0].total_mv, 100.5)
            self.assertEqual(bars[0].circ_mv, 80.5)
            self.assertEqual(bars[0].industry_l1, "银行")
            self.assertEqual(bars[0].industry_code_l1, "801780")
            self.assertIsNone(bars[0].financial_pub_date)
            self.assertIsNone(bars[0].financial_report_date)

    def test_fetch_resume_logs_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "daily"
            calls = []
            original = data_sources._fetch_symbol
            try:
                def fake_fetch(source, symbol, start_date, end_date, adjust, tushare_token):
                    calls.append(symbol)
                    return [
                        {"date": f"2024-01-{day:02d}", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 100}
                        for day in range(1, 6)
                    ]

                data_sources._fetch_symbol = fake_fetch
                summary = data_sources.fetch_daily_data(
                    source="tushare",
                    output_dir=output_dir,
                    start_date="20240101",
                    end_date="20240105",
                    symbols=["000001"],
                    min_rows=5,
                    sleep_seconds=0,
                )
                self.assertEqual(summary.succeeded, 1)
                self.assertEqual(calls, ["000001"])
                second = data_sources.fetch_daily_data(
                    source="tushare",
                    output_dir=output_dir,
                    start_date="20240101",
                    end_date="20240107",
                    symbols=["000001"],
                    min_rows=5,
                    sleep_seconds=0,
                )
                self.assertEqual(second.skipped, 1)
                self.assertEqual(calls, ["000001"])
                self.assertTrue((root / "fetch_manifest.jsonl").exists())
                self.assertTrue((output_dir / "000001.csv.meta.json").exists())
                audit = audit_data_store(
                    data_dir=output_dir,
                    manifest_path=root / "fetch_manifest.jsonl",
                    failures_path=root / "fetch_failures.jsonl",
                    stock_basic_path=root / "stock_basic.csv",
                    universe_path=root / "universe.csv",
                )
                self.assertEqual(audit["daily"]["csv_count"], 1)
                self.assertEqual(audit["daily"]["meta_count"], 1)
                self.assertEqual(audit["manifest"]["status_counts"]["success"], 1)
            finally:
                data_sources._fetch_symbol = original


if __name__ == "__main__":
    unittest.main()
