import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verification_history as vh
import audit_live_sources as audit
import audit_16_day_source_coverage as horizon


class ForecastVerificationGateTests(unittest.TestCase):
    def eligible_rows(self, **overrides):
        base = {
            "sample_count": 250,
            "wet_sample_count": 25,
            "distinct_vintage_count": 25,
            "Weight_error_mm": 1.2,
            "probability_sample_count": 250,
            "probability_wet_sample_count": 25,
            "probability_vintage_count": 25,
            "Brier_score": 0.12,
        }
        base.update(overrides)
        return {f"source-{i}": dict(base) for i in range(3)}

    def test_course_cache_splitter_supports_local_validation_artifact(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "split_forecast_cache.py").read_text(encoding="utf-8")
        self.assertIn('SOURCE_FILE = os.environ.get("FORECAST_CACHE_PATH")', source)
        self.assertIn('if SOURCE_FILE:', source)
        self.assertIn('Path(SOURCE_FILE).read_text(encoding="utf-8")', source)

    def test_course_cache_splitter_rejects_stale_source_cache(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "split_forecast_cache.py").read_text(encoding="utf-8")
        self.assertIn("MAX_CACHE_AGE_HOURS = 4", source)
        self.assertIn("age_hours > MAX_CACHE_AGE_HOURS", source)
        self.assertIn("Source forecast cache is stale or future-dated", source)

    def test_core_source_count_requires_nine_valid_seven_field_rows(self):
        valid = [{"temp": 22, "feel": 22, "mm": 0, "wind": 3, "dir": 180, "rh": 60, "code": 1} for _ in range(9)]
        entry = {"dates": {"2026-11-29": {"modelRows": {"ECMWF IFS": valid, "NOAA GFS": valid[:8]}}}}
        self.assertEqual(horizon.core_source_count(entry, "2026-11-29"), 1)

    def test_provider_horizon_uses_provider_specific_daylight_windows(self):
        vc_rows = [
            {"time": f"2026-11-29T{hour:02d}:00", "temperature_2m": 22, "precipitation": 0, "wind_speed_10m": 3}
            for hour in range(5, 14)
        ] + [{"time": "2026-11-29T18:00", "temperature_2m": 22, "precipitation": 0, "wind_speed_10m": 3}]
        foreca_rows = [
            {"time": f"2026-11-29T{hour:02d}:00", "temperature_2m": 22, "precipitation": 0, "wind_speed_10m": 3}
            for hour in range(6, 15)
        ] + [{"time": "2026-11-29T05:00", "temperature_2m": 22, "precipitation": 0, "wind_speed_10m": 3}]
        vc_entry = {"2026-11-29": {"providers": {"Visual Crossing": {"status": "ok", "hourly": vc_rows}}}}
        foreca_entry = {"2026-11-29": {"providers": {"Foreca": {"status": "ok", "hourly": foreca_rows}}}}
        self.assertEqual(horizon.provider_valid_hour_count(vc_entry, "Visual Crossing", "2026-11-29"), 9)
        self.assertEqual(horizon.provider_valid_hour_count(foreca_entry, "Foreca", "2026-11-29"), 9)

    def test_live_source_audit_accepts_local_dry_run_course_cache(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "audit_live_sources.py").read_text(encoding="utf-8")
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "controlled-course-cache-validation.yml").read_text(encoding="utf-8")
        self.assertIn('os.environ.get("COURSE_CACHE_DIR")', source)
        self.assertIn("load_course_cache_index()", source)
        self.assertIn("fetch_course_cache_payload(rel)", source)
        self.assertIn("COURSE_CACHE_DIR: ${{ runner.temp }}/course-cache", workflow)

    def test_controlled_course_cache_validation_is_read_only(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "controlled-course-cache-validation.yml").read_text(encoding="utf-8")
        self.assertIn("contents: read", workflow)
        self.assertIn("python scripts/split_forecast_cache.py", workflow)
        self.assertIn("actions/upload-artifact@v4", workflow)
        self.assertNotIn("git push", workflow)

    def test_course_cache_publisher_uses_guarded_snapshot_push(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish-course-cache.yml").read_text(encoding="utf-8")
        helper = (Path(__file__).resolve().parents[1] / "scripts" / "push_cache_snapshot.py").read_text(encoding="utf-8")
        self.assertIn('python "$RUNNER_TEMP/push_cache_snapshot.py" course-cache', workflow)
        self.assertIn("--force-with-lease=", helper)
        self.assertIn("candidate_time <= previous_time", helper)
        self.assertNotIn("git push origin HEAD:refs/heads/course-cache --force", workflow)

    def test_course_cache_publisher_runs_after_upstream_hourly_build(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish-course-cache.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "37 * * * *"', workflow)

    def test_course_cache_splitter_blocks_incomplete_core_model_coverage(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "split_forecast_cache.py").read_text(encoding="utf-8")
        self.assertIn("def validate_core_model_coverage(courses, model_names, forecast_date):", source)
        self.assertIn("if len(courses) != 57:", source)
        self.assertIn("CORE_VALID_FIELDS = (\"temp\", \"feel\", \"mm\", \"wind\", \"dir\", \"rh\", \"code\")", source)
        self.assertIn("len(valid_core_rows(rows_by_model.get(model, []))) >= 9", source)
        self.assertIn("if len(available) < 5:", source)
        self.assertIn("validate_core_model_coverage(courses, model_names, forecast_date)", source)

    def test_hourly_probability_weights_require_three_current_sources(self):
        source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn("function weightedRainValue(pairs,weights,key,minSources=3)", source)
        self.assertIn('weightedRainValue(pairs,probabilityWeights,"rain")', source)
        self.assertNotIn('weightedRainValue(pairs,probabilityWeights,"rain",1)', source)

    def test_live_audit_rejects_stale_forecast_index(self):
        now = datetime(2026, 11, 29, 12, 0, tzinfo=vh.TZ)
        with self.assertRaisesRegex(RuntimeError, "stale or future-dated"):
            audit.validate_index_freshness(
                {"generated_at": "2026-11-29T06:00:00+08:00"},
                "Core forecast cache", 4, now=now
            )
        age = audit.validate_index_freshness(
            {"generated_at": "2026-11-29T10:00:00+08:00"},
            "Core forecast cache", 4, now=now
        )
        self.assertAlmostEqual(age, 2.0)

    def test_provider_day_requirements_shrink_with_remaining_play_window(self):
        afternoon = datetime(2026, 12, 3, 13, 27, tzinfo=audit.TAIPEI_TZ)
        self.assertEqual(
            audit.provider_day_requirements("2026-12-03", now=afternoon),
            ("2026-12-03", 13, 6),
        )

        near_close = datetime(2026, 12, 3, 18, 55, tzinfo=audit.TAIPEI_TZ)
        self.assertEqual(
            audit.provider_day_requirements("2026-12-03", now=near_close),
            ("2026-12-03", 18, 1),
        )

    def test_provider_day_requirements_roll_to_tomorrow_after_play_window(self):
        evening = datetime(2026, 12, 3, 19, 0, tzinfo=audit.TAIPEI_TZ)
        self.assertEqual(
            audit.provider_day_requirements("2026-12-03", now=evening),
            ("2026-12-04", 6, 9),
        )

        before_dawn = datetime(2026, 12, 3, 5, 30, tzinfo=audit.TAIPEI_TZ)
        self.assertEqual(
            audit.provider_day_requirements("2026-12-03", now=before_dawn),
            ("2026-12-03", 6, 9),
        )

    def test_live_provider_audit_accepts_six_remaining_afternoon_hours(self):
        now = datetime(2026, 12, 3, 13, 27, tzinfo=audit.TAIPEI_TZ)
        index = {"courses": {"礁溪": "courses/test.json"}}
        for provider_name, source_hours in (
            ("Visual Crossing", range(12, 18)),
            ("Foreca", range(13, 19)),
        ):
            rows = [
                {
                    "time": f"2026-12-03T{hour:02d}:00",
                    "temperature_2m": 24,
                    "precipitation": 0,
                    "wind_speed_10m": 3,
                }
                for hour in source_hours
            ]
            payload = {
                "courses": {
                    "礁溪": {
                        "2026-12-03": {
                            "providers": {
                                provider_name: {"status": "ok", "hourly": rows}
                            }
                        }
                    }
                }
            }
            with patch.object(audit, "fetch_json", return_value=payload):
                self.assertTrue(
                    audit.audit_provider_course(
                        "礁溪", index, "https://example.invalid/",
                        provider_name, "2026-12-03", now=now
                    )
                )

    def test_live_audit_requires_five_core_models_per_course(self):
        rows = {
            model: [{"time": f"{hour:02d}:00", "temp": 22, "feel": 22, "mm": 0,
                     "wind": 3, "dir": 180, "rh": 60, "code": 1} for hour in range(6, 19)]
            for model in vh.CORE_MODEL_SOURCES[:5]
        }
        entry = {"dates": {"2026-11-29": {"modelRows": rows}}}
        self.assertEqual(
            len(audit.validate_core_course_coverage("Test Course", entry, "2026-11-29")),
            5
        )
        entry["dates"]["2026-11-29"]["modelRows"].pop(vh.CORE_MODEL_SOURCES[0])
        with self.assertRaisesRegex(RuntimeError, "only 4/6"):
            audit.validate_core_course_coverage("Test Course", entry, "2026-11-29")

    def test_all_sixteen_lead_days_are_archived(self):
        self.assertEqual(tuple(range(1, 17)), vh.LEADS)

    def test_live_audit_does_not_count_null_only_horizon_rows(self):
        rows = {
            model: [{
                "time": f"{hour:02d}:00", "temp": 22, "feel": 22, "mm": 0,
                "wind": 3, "dir": 180, "rh": 60, "code": 1,
            } for hour in range(6, 19)]
            for model in vh.CORE_MODEL_SOURCES[:5]
        }
        for row in rows[vh.CORE_MODEL_SOURCES[0]]:
            row["temp"] = None
        entry = {"dates": {"2026-11-29": {"modelRows": rows}}}
        with self.assertRaisesRegex(RuntimeError, "only 4/6"):
            audit.validate_core_course_coverage("Test Course", entry, "2026-11-29")

    def test_daily_forecast_requires_nine_valid_hours_per_source_field(self):
        source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn("hi:v.temp.length>=9?Math.max(...v.temp):null", source)
        self.assertIn("feel:v.feel.length>=9?dailyMedian(v.feel):null", source)
        self.assertIn("prob:v.prob.length>=9?Math.max(...v.prob):null", source)
        self.assertIn("gust:v.gust.length>=9?Math.max(...v.gust):null", source)

    def test_daily_forecast_reports_low_source_count_dates(self):
        source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn("lowSourceDates=rows.filter(x=>(Number(x.modelCount)||0)<3)", source)
        self.assertIn("低於3個氣溫來源的日期：", source)
        self.assertIn("降雨機率來源數：", source)

    def test_external_provider_sources_require_valid_hourly_rows(self):
        source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn("available:hasNumericValue(x.temperature_2m)&&hasNumericValue(x.precipitation)&&hasNumericValue(x.wind_speed_10m)", source)
        self.assertIn("rows.filter(row=>row.available!==false)", source)
        self.assertIn("usable:rows.length>=9", source)
        self.assertIn("filter(name=>active.v2ProviderStatus[name]?.usable)", source)
        self.assertIn("vcRows=(await loadVisualCrossingRainRows(p.name,date)).filter(row=>row.available!==false)", source)
        self.assertIn("if(vcRows.length>=9)", source)

    def test_hourly_cache_does_not_count_null_only_rows(self):
        source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn('["temp","feel","mm","wind","dir","rh","code"].every(k=>hasNumericValue(x[k]))', source)
        self.assertIn("if(usable.length>=9)", source)

    def test_old_six_lead_vintage_is_not_treated_as_complete(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "verification_history.py").read_text(encoding="utf-8")
        self.assertIn('previous_vintage.get("lead_days") == list(LEADS)', source)

    def test_vc_and_foreca_join_all_eight_hourly_weather_fields(self):
        source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn("const sourceRows={...modelRows,...externalRainRows}", source)
        self.assertIn("const pairs=names.map(name=>", source)
        self.assertIn("const rs=pairs.map(x=>x.row)", source)
        self.assertIn('temp:weightedTemp===null?get("temp"):weightedTemp', source)
        self.assertIn('wind:weightedWind===null?get("wind"):weightedWind', source)
        self.assertIn('gust:weightedGust===null?get("gust"):weightedGust', source)
        self.assertIn("const weightedTemp=weightedRainValue(pairs,variableWeights.temperature_c", source)
        self.assertIn("const weightedWind=weightedRainValue(pairs,variableWeights.wind_speed_kmh", source)
        self.assertIn("const weightedHumidity=weightedRainValue(pairs,variableWeights.relative_humidity_pct", source)
        self.assertIn("const hasWeatherSources=weights=>", source)
        self.assertIn("const candidate=hasWeatherSources(local)?local:global", source)
        self.assertIn("ageHours > 36", source)
        self.assertIn("function hasNumericValue(value)", source)
        self.assertIn("externalRainRows,variableWeights", source)
        self.assertIn("const weightDoc=await loadVerificationWeights()", source)
        self.assertIn('const block=weightDoc?.variables?.[variable]', source)
        self.assertIn('const global=block?.lead_days?.[String(leadDays)]', source)
        self.assertIn('const hi=weighted(tempHighWeights,"hi"),lo=weighted(tempLowWeights,"lo")', source)
        self.assertIn('weightDoc?.daily_variables?.[variable]?.lead_days?.[leadKey]', source)
        self.assertIn('const dailyRain=weightDoc?.daily_variables?.rain_mm', source)
        self.assertIn('const amountWeights=hasThreeSources(localRain?.amount_weights)?localRain.amount_weights:globalRain?.amount_weights', source)
        self.assertIn('fetchDailyForecast(p.lat,p.lon,p.name)', source)
        self.assertIn('const externalResults=await Promise.allSettled(["Visual Crossing","Foreca"]', source)
        self.assertIn('const pairs=good.concat(externalGood)', source)
        self.assertIn('result.value.rows.filter(row=>row.available!==false)', source)
        self.assertIn('if(rows.length<9)return', source)
        self.assertIn('gust:gust.length>=9?Math.max(...gust):null', source)
        self.assertIn('氣溫有效來源數：', source)
        self.assertIn('降雨機率來源數：', source)
        self.assertIn('低於3個氣溫來源的日期：', source)

    def test_forecast_archive_contains_weather_variables_and_vc_hour_alignment(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "verification_history.py").read_text(encoding="utf-8")
        self.assertIn('"temp_c": r.get("temp")', source)
        self.assertIn('"wind_kmh": r.get("wind")', source)
        self.assertIn('"humidity_pct": r.get("rh")', source)
        self.assertIn('"temperature_c": weather.get("temperature_c")', source)
        self.assertIn('def build_actual_weather_hourly(now: datetime):', source)
        self.assertIn('weather_time = str(row.get("weather_time") or row.get("time") or "")', source)
        self.assertIn('f"{(int(str(r.get(\'time\', \'\'))[11:13]) + 1):02d}:00"', source)

    def test_dry_only_pairs_never_activate_amount_weights(self):
        rows = self.eligible_rows(wet_sample_count=0, Weight_error_mm=None)
        self.assertIsNone(
            vh.normalized_weights(rows, "Weight_error_mm", vh.MIN_GLOBAL_PAIRS, 2000)
        )

    def test_rain_event_threshold_is_strictly_greater_than_point_one_mm(self):
        boundary = vh.Score()
        boundary.add(0.1, 0.1, 50, "v1")
        result = boundary.result()
        self.assertEqual(result["wet_sample_count"], 0)
        self.assertEqual(result["probability_wet_sample_count"], 0)
        self.assertEqual(result["hit"], 0)
        self.assertEqual(result["correct_negative"], 1)

        wet = vh.Score()
        wet.add(0.11, 0.11, 50, "v2")
        wet_result = wet.result()
        self.assertEqual(wet_result["wet_sample_count"], 1)
        self.assertEqual(wet_result["probability_wet_sample_count"], 1)
        self.assertEqual(wet_result["hit"], 1)

        pwa_source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
        self.assertIn("if(Number(x.mm)>0.1)", pwa_source)
        self.assertNotIn("if(Number(x.mm)>=0.1)", pwa_source)

    def test_probability_weights_require_wet_probability_samples(self):
        rows = self.eligible_rows(probability_wet_sample_count=0)
        self.assertIsNone(
            vh.normalized_weights(rows, "Brier_score", vh.MIN_GLOBAL_PAIRS, 2000)
        )

    def test_probability_weights_require_their_own_vintage_coverage(self):
        rows = self.eligible_rows(probability_vintage_count=19)
        self.assertIsNone(
            vh.normalized_weights(rows, "Brier_score", vh.MIN_GLOBAL_PAIRS, 2000)
        )

    def test_amount_weights_require_distinct_forecast_vintages(self):
        rows = self.eligible_rows(distinct_vintage_count=19)
        self.assertIsNone(
            vh.normalized_weights(rows, "Weight_error_mm", vh.MIN_GLOBAL_PAIRS, 2000)
        )

    def test_valid_weights_are_normalized_and_capped(self):
        rows = self.eligible_rows()
        weights = vh.normalized_weights(
            rows, "Weight_error_mm", vh.MIN_GLOBAL_PAIRS, 2000
        )
        self.assertIsNotNone(weights)
        self.assertAlmostEqual(sum(weights.values()), 1.0, places=4)
        self.assertTrue(all(value <= 0.35 for value in weights.values()))

    def test_probability_wet_count_only_uses_rows_with_probability(self):
        score = vh.Score()
        score.add(0.0, 0.0, 30, "2026-11-01")
        score.add(0.0, 0.5, None, "2026-11-02")
        result = score.result()
        self.assertEqual(result["wet_sample_count"], 1)
        self.assertEqual(result["probability_wet_sample_count"], 0)
        self.assertEqual(result["probability_sample_count"], 1)
        self.assertEqual(result["distinct_vintage_count"], 2)
        self.assertEqual(result["probability_vintage_count"], 1)

    def test_continuous_score_reports_mae_rmse_bias_and_vintages(self):
        score = vh.ContinuousScore()
        score.add(20.0, 22.0, "v1")
        score.add(25.0, 24.0, "v2")
        result = score.result()
        self.assertEqual(result["sample_count"], 2)
        self.assertEqual(result["distinct_vintage_count"], 2)
        self.assertEqual(result["MAE"], 1.5)
        self.assertEqual(result["Bias"], -0.5)
        self.assertAlmostEqual(result["RMSE"], (2.5 ** 0.5), places=3)

    def test_continuous_weights_include_every_qualified_eight_source_provider(self):
        rows = {
            "ECMWF IFS": {"sample_count": 250, "distinct_vintage_count": 25, "MAE": 1.0},
            "NOAA GFS": {"sample_count": 250, "distinct_vintage_count": 25, "MAE": 1.5},
            "DWD ICON": {"sample_count": 250, "distinct_vintage_count": 25, "MAE": 2.0},
            "Visual Crossing": {"sample_count": 500, "distinct_vintage_count": 40, "MAE": 0.1},
            "Foreca": {"sample_count": 300, "distinct_vintage_count": 30, "MAE": 1.2},
        }
        weights = vh.normalized_continuous_weights(rows, 200, 20, 2000)
        self.assertEqual(set(weights), set(rows))
        self.assertAlmostEqual(sum(weights.values()), 1.0, places=4)
        self.assertTrue(all(value <= 0.35 for value in weights.values()))

    def test_continuous_weights_reject_insufficient_samples_or_vintages(self):
        rows = {
            name: {"sample_count": 199, "distinct_vintage_count": 25, "MAE": 1.0}
            for name in vh.CORE_MODEL_SOURCES[:3]
        }
        self.assertIsNone(vh.normalized_continuous_weights(rows, 200, 20, 2000))
        for row in rows.values():
            row["sample_count"] = 250
            row["distinct_vintage_count"] = 19
        self.assertIsNone(vh.normalized_continuous_weights(rows, 200, 20, 2000))

    def test_forecast_archive_excludes_null_only_model_rows(self):
        source = (Path(__file__).resolve().parents[1] / "scripts" / "verification_history.py").read_text(encoding="utf-8")
        self.assertIn('any(r.get(field) is not None for field in ("temp", "mm", "wind", "rh", "code"))', source)

    def test_daily_verification_pairs_align_vc_rain_period_and_weather_hour(self):
        valid_date = "2026-11-21"
        course_key = vh.name_key("Test Course")
        actual_rain = {course_key: {}}
        actual_weather = {course_key: {}}
        rows = []
        for offset in range(9):
            rain_hour = 5 + offset
            weather_hour = 6 + offset
            actual_rain[course_key][(valid_date, rain_hour)] = {"precip_mm": 1.0}
            actual_weather[course_key][(valid_date, weather_hour)] = {
                "temperature_c": 22.0 + offset,
                "wind_speed_kmh": 7.2,
                "wind_gust_kmh": 10.8,
                "relative_humidity_pct": 60.0,
            }
            rows.append({
                "time": f"{rain_hour:02d}:00",
                "weather_time": f"{weather_hour:02d}:00",
                "precip_mm": 0.2,
                "precip_probability_pct": 30,
                "temp_c": 23.0 + offset,
                "wind_kmh": 8.0,
                "gust_kmh": 12.0,
                "humidity_pct": 62.0,
            })
        paired = vh.build_daily_verification_pairs(
            "Visual Crossing", rows, valid_date, course_key, actual_rain, actual_weather
        )
        self.assertEqual(len(paired["rain"]), 9)
        self.assertEqual(len(paired["temperature"]), 9)
        self.assertEqual(len(paired["wind"]), 9)
        self.assertEqual(len(paired["gust"]), 9)
        self.assertEqual(len(paired["humidity"]), 9)
        self.assertEqual(paired["rain"][0], (0.2, 1.0, 30))
        self.assertEqual(paired["temperature"][0], (23.0, 22.0))

    def test_daily_verification_requires_nine_paired_hours_for_main_metrics(self):
        valid_date = "2026-11-21"
        course_key = vh.name_key("Test Course")
        actual_rain = {course_key: {}}
        actual_weather = {course_key: {}}
        rows = []
        for offset in range(8):
            rain_hour = 5 + offset
            weather_hour = 6 + offset
            actual_rain[course_key][(valid_date, rain_hour)] = {"precip_mm": 0.5}
            actual_weather[course_key][(valid_date, weather_hour)] = {
                "temperature_c": 22.0,
                "wind_speed_kmh": 7.2,
                "wind_gust_kmh": 10.8,
                "relative_humidity_pct": 60.0,
            }
            rows.append({
                "time": f"{rain_hour:02d}:00",
                "weather_time": f"{weather_hour:02d}:00",
                "precip_mm": 0.2,
                "precip_probability_pct": 20,
                "temp_c": 23.0,
                "wind_kmh": 8.0,
                "gust_kmh": 12.0,
                "humidity_pct": 62.0,
            })
        paired = vh.build_daily_verification_pairs(
            "Visual Crossing", rows, valid_date, course_key, actual_rain, actual_weather
        )
        self.assertEqual(len(paired["rain"]), 8)
        self.assertLess(len(paired["rain"]), 9)

    def test_cwa_weather_observations_are_hour_aligned_and_wind_converted(self):
        original_root = vh.ROOT
        with tempfile.TemporaryDirectory() as temp_dir:
            vh.ROOT = Path(temp_dir)
            obs_dir = vh.ROOT / "observations"
            obs_dir.mkdir()
            snapshot = {
                "snapshot_schema_version": 2,
                "courses": {
                    "TWG001": {
                        "course_name": "Test Course",
                        "weather_station_code": "466900",
                        "weather_station_observed_at": "2026-11-27T02:00:00+00:00",
                        "weather_station_distance_km": 5.0,
                        "weather_station_quality_status": "passed",
                        "weather_station_observation_age_minutes": 10,
                        "temperature_c": 22.0,
                        "relative_humidity_pct": 60,
                        "wind_speed_ms": 2.0,
                        "wind_gust_ms": 3.0,
                        "wind_direction_deg": 150,
                    }
                },
            }
            vh.write_gzip_jsonl(obs_dir / "2026-11-27.jsonl.gz", [snapshot])
            actual = vh.build_actual_weather_hourly(
                datetime(2026, 11, 28, 12, 0, tzinfo=vh.TZ)
            )
            row = actual[vh.name_key("Test Course")][("2026-11-27", 10)]
            self.assertEqual(row["temperature_c"], 22.0)
            self.assertEqual(row["relative_humidity_pct"], 60)
            self.assertAlmostEqual(row["wind_speed_kmh"], 7.2, places=2)
            self.assertAlmostEqual(row["wind_gust_kmh"], 10.8, places=2)
        vh.ROOT = original_root

    def test_stale_or_distant_weather_station_is_excluded(self):
        original_root = vh.ROOT
        with tempfile.TemporaryDirectory() as temp_dir:
            vh.ROOT = Path(temp_dir)
            obs_dir = vh.ROOT / "observations"
            obs_dir.mkdir()
            base = {
                "course_name": "Test Course",
                "weather_station_code": "466900",
                "weather_station_observed_at": "2026-11-27T02:00:00+00:00",
                "weather_station_distance_km": 5.0,
                "weather_station_quality_status": "passed",
                "weather_station_observation_age_minutes": 120,
                "temperature_c": 22.0,
                "relative_humidity_pct": 60,
                "wind_speed_ms": 2.0,
                "wind_gust_ms": None,
            }
            snapshot = {"snapshot_schema_version": 2, "courses": {"TWG001": base}}
            vh.write_gzip_jsonl(obs_dir / "2026-11-27.jsonl.gz", [snapshot])
            actual = vh.build_actual_weather_hourly(
                datetime(2026, 11, 28, 12, 0, tzinfo=vh.TZ)
            )
            self.assertEqual(actual, {})
        vh.ROOT = original_root


    def test_full_verification_writes_weather_scores_without_early_weights(self):
        original_root = vh.ROOT
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                vh.ROOT = Path(temp_dir)
                (vh.ROOT / "forecasts").mkdir()
                (vh.ROOT / "observations").mkdir()
                archive = {
                    "issue_date": "2026-11-20",
                    "courses": {
                        "Test Course": {
                            "valid_dates": {
                                "2026-11-21": {
                                    "lead_days": 1,
                                    "sources": {
                                        "ECMWF IFS": [{
                                            "time": "10:00",
                                            "weather_time": "10:00",
                                            "precip_mm": 0.0,
                                            "precip_probability_pct": 20,
                                            "temp_c": 23.0,
                                            "wind_kmh": 8.0,
                                            "gust_kmh": 12.0,
                                            "humidity_pct": 62.0,
                                        }]
                                    },
                                }
                            }
                        }
                    },
                }
                vh.write_gzip_json(vh.ROOT / "forecasts" / "2026-11-20.json.gz", archive)
                observation = {
                    "snapshot_schema_version": 2,
                    "courses": {
                        "TWG001": {
                            "course_name": "Test Course",
                            "station_code": "rain-station",
                            "station_observed_at": "2026-11-21T02:00:00+00:00",
                            "distance_km": 5.0,
                            "quality_status": "passed",
                            "precipitation_10m_mm": 0.0,
                            "precipitation_1h_mm": 0.0,
                            "weather_station_code": "weather-station",
                            "weather_station_observed_at": "2026-11-21T02:00:00+00:00",
                            "weather_station_distance_km": 5.0,
                            "weather_station_quality_status": "passed",
                            "weather_station_observation_age_minutes": 10,
                            "temperature_c": 22.0,
                            "relative_humidity_pct": 60.0,
                            "wind_speed_ms": 2.0,
                            "wind_gust_ms": 3.0,
                        }
                    },
                }
                vh.write_gzip_jsonl(
                    vh.ROOT / "observations" / "2026-11-21.jsonl.gz",
                    [observation],
                )
                report = vh.verify_and_weight(
                    datetime(2026, 11, 28, 12, 0, tzinfo=vh.TZ)
                )
                metrics = __import__("json").loads(
                    (vh.ROOT / "verification" / "metrics" / "latest.json").read_text(encoding="utf-8")
                )
                weights = __import__("json").loads(
                    (vh.ROOT / "verification" / "weights.json").read_text(encoding="utf-8")
                )
                temperature = metrics["variables"]["temperature_c"]["lead_days"]["1"]["ECMWF IFS"]
                wind = metrics["variables"]["wind_speed_kmh"]["lead_days"]["1"]["ECMWF IFS"]
                self.assertEqual(temperature["sample_count"], 1)
                self.assertEqual(temperature["MAE"], 1.0)
                self.assertAlmostEqual(wind["MAE"], 0.8, places=2)
                self.assertEqual(report["actual_weather_course_hours"], 1)
                self.assertEqual(weights["status"], "warming_up")
                self.assertIsNone(weights["variables"]["temperature_c"]["lead_days"]["1"])
                self.assertEqual(metrics["daily_variables"]["temperature_high_c"]["lead_days"]["1"], {})
                self.assertIsNone(weights["daily_variables"]["temperature_high_c"]["lead_days"]["1"])
                self.assertIsNone(weights["daily_variables"]["rain_mm"]["lead_days"]["1"]["amount_weights"])
                self.assertEqual(report["verified_daily_variables"], [
                    "temperature_high_c", "temperature_low_c", "wind_speed_kmh",
                    "wind_gust_kmh", "relative_humidity_pct", "rain_mm"
                ])
        finally:
            vh.ROOT = original_root


class TemperatureVerificationReportTests(unittest.TestCase):
    def test_temperature_report_is_provisional_until_sample_and_vintage_gates_pass(self):
        metrics = {
            "generated_at": "2026-12-02T12:00:00+08:00",
            "verification_window_days": 60,
            "variables": {
                "temperature_c": {
                    "lead_days": {
                        "1": {
                            "ECMWF IFS": {
                                "sample_count": 54, "distinct_vintage_count": 1,
                                "MAE": 1.2, "RMSE": 1.5, "Bias": -0.7,
                            }
                        }
                    },
                    "by_course": {"Course A": {"1": {"ECMWF IFS": {"sample_count": 1}}}},
                }
            },
            "daily_variables": {
                "temperature_high_c": {"lead_days": {"1": {}}},
                "temperature_low_c": {"lead_days": {"1": {}}},
            },
        }
        report = vh.build_temperature_verification_report(
            metrics, {"variables": {"temperature_c": {"lead_days": {"1": None}}}}
        )
        self.assertEqual(report["status"], "warming_up")
        row = report["hourly_temperature"]["1"]["sources"]["ECMWF IFS"]
        self.assertEqual(row["bias_direction"], "cool")
        self.assertFalse(row["weighting_eligible"])
        self.assertEqual(report["weighting_gates"]["minimum_samples_per_source_and_lead"], vh.MIN_GLOBAL_PAIRS)

    def test_temperature_report_detects_active_weights_only_when_three_sources_exist(self):
        metrics = {
            "variables": {"temperature_c": {"lead_days": {"1": {}}}},
            "daily_variables": {},
        }
        weights = {
            "variables": {"temperature_c": {"lead_days": {
                "1": {"ECMWF IFS": 0.34, "NOAA GFS": 0.33, "DWD ICON": 0.33}
            }}}
        }
        report = vh.build_temperature_verification_report(metrics, weights)
        self.assertEqual(report["status"], "active")
        self.assertEqual(report["weighting_gates"]["fusion_weighting_active_leads"], ["1"])


if __name__ == "__main__":
    unittest.main()
