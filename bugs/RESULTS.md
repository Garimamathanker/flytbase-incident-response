# Results

Made from `evidence/summary.json` and the `report.json` of each run. The only exception is marked "not in evidence".

"Level" is the level of the scenario tests that failed. Other failed tests have no level. `test_freshness.py` has no level in its name; it is counted as level 3.

## Bugs

| Bug | What the user sees | Level | Detected | Tests that failed | Evidence |
|---|---|---|---|---|---|
| `BUG_DUPLICATE_JOIN` | One double click on Join shows the same name twice: `Asha #5e08` and `Asha #45f3`. | 1 | Yes (19/21 passed) | `test_incident_page.py::test_two_browsers_join_once`<br>`test_level1.py::test_double_click_joins_once` | [report](evidence/BUG_DUPLICATE_JOIN/report.html) |
| `BUG_MARKER_NOT_BROADCAST` | A marker does not appear on the other person's screen. | 1, 3 | Yes (14/21 passed) | `test_chat_markers.py::test_chat_marker_direct_message_and_late_join`<br>`test_chat_markers.py::test_connection_lost_keeps_drafts_and_catches_up`<br>`test_level1.py::test_whole_journey`<br>`test_level3.py::test_marker_reaches_the_other_once`<br>`test_level3.py::test_offline_sends_arrive_once`<br>`test_level3.py::test_lost_answer_is_not_sent_twice`<br>`test_level3.py::test_history_order_and_actors` | [report](evidence/BUG_MARKER_NOT_BROADCAST/report.html) |
| `BUG_HISTORY_WRONG` | History shows the wrong person on lines (for example `Asha joined` twice). The API gives the events in reverse order. | 1, 3 | Yes (17/21 passed) | `test_chat_markers.py::test_chat_marker_direct_message_and_late_join`<br>`test_chat_markers.py::test_connection_lost_keeps_drafts_and_catches_up`<br>`test_level1.py::test_whole_journey`<br>`test_level3.py::test_history_order_and_actors` | [report](evidence/BUG_HISTORY_WRONG/report.html) |
| `BUG_DUPLICATE_ON_RECOVERY` | After the answer is lost and the message is sent again, it shows twice: `Only one of me`, `Only one of me`. | 3 | Yes (19/21 passed) | `test_chat_markers.py::test_not_sent_until_confirmed_then_retry`<br>`test_level3.py::test_lost_answer_is_not_sent_twice` | [report](evidence/BUG_DUPLICATE_ON_RECOVERY/report.html) |
| `BUG_TELEMETRY_WRONG_DRONE` | The page shows drone-1 with values that drone-1 did not send. | 2 | Yes (20/21 passed) | `test_level2.py::test_drone_telemetry_matches_the_socket` | [report](evidence/BUG_TELEMETRY_WRONG_DRONE/report.html) |
| `BUG_STALE_SHOWS_LIVE` | After the simulator goes offline, all 4 drones still look Live. | 3 | Yes (21/22 passed) | `test_freshness.py::test_old_data_never_looks_live` | [report](evidence/BUG_STALE_SHOWS_LIVE/report.html) |

**Suite size:** the all-off baseline is now 22/22 (the first five bugs were measured when the suite had 21 tests); an all-off run 8 minutes earlier gave 21/22, because `test_chat_marker_direct_message_and_late_join` failed, and the earlier freshness-only run passed 1 with the flag off and failed 1 with the flag on (these four runs are not in evidence).

**First try missed one bug:** with `BUG_TELEMETRY_WRONG_DRONE` on, the older version of the suite did not detect it (21/21 passed, [report](evidence/BUG_TELEMETRY_WRONG_DRONE-before-test-change/report.html)). The table shows the run after `test_drone_telemetry_matches_the_socket` was improved.

## Runs with every bug off

| Run | Result | Started | Evidence |
|---|---|---|---|
| baseline-1 | 21/21 passed | 2026-12-02T20:11:36+05:30 | [report](evidence/baseline-1/report.html) |
| baseline-2 | 21/21 passed | 2026-12-02T20:16:13+05:30 | [report](evidence/baseline-2/report.html) |
| baseline-3 | 21/21 passed | 2026-12-02T20:20:06+05:30 | [report](evidence/baseline-3/report.html) |
| final-off | 21/21 passed | 2026-12-03T09:18:31+05:30 | [report](evidence/final-off/report.html) |

Baselines 1 to 3 and the first four bugs ran before the telemetry test was improved. Only `final-off`, `BUG_TELEMETRY_WRONG_DRONE` and `BUG_STALE_SHOWS_LIVE` ran with the improved test.

## All runs

| Run | Passed | Failed | Exit code | Started |
|---|---|---|---|---|
| baseline-1 | 21 | 0 | 0 | 2026-12-02T20:11:36+05:30 |
| baseline-2 | 21 | 0 | 0 | 2026-12-02T20:16:13+05:30 |
| baseline-3 | 21 | 0 | 0 | 2026-12-02T20:20:06+05:30 |
| BUG_DUPLICATE_JOIN | 19 | 2 | 1 | 2026-12-02T20:26:03+05:30 |
| BUG_MARKER_NOT_BROADCAST | 14 | 7 | 1 | 2026-12-02T20:31:21+05:30 |
| BUG_HISTORY_WRONG | 17 | 4 | 1 | 2026-12-02T20:37:01+05:30 |
| BUG_DUPLICATE_ON_RECOVERY | 19 | 2 | 1 | 2026-12-02T20:42:01+05:30 |
| BUG_TELEMETRY_WRONG_DRONE-before-test-change | 21 | 0 | 0 | 2026-12-03T09:09:14+05:30 |
| BUG_TELEMETRY_WRONG_DRONE | 20 | 1 | 1 | 2026-12-03T09:14:31+05:30 |
| final-off | 21 | 0 | 0 | 2026-12-03T09:18:31+05:30 |
| BUG_STALE_SHOWS_LIVE | 21 | 1 | 1 | 2026-12-03T12:25:19+05:30 |

## Not covered

No test in these reports checks:

- map
- video
- starter faults other than `sim-offline`
- performance
- security (apart from direct message privacy in one test)
