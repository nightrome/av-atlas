# Which official leaderboards ban automated reading?

Read on 2026-12-01 for about 70 datasets and benchmarks. The maintainer's decision on the same day: read the leaderboards that do
not explicitly ban automated reading (sections 2 and 3 below, as far as they can be read without working around a bot check),
leave out those that do (section 1), and say so in one note on the leaderboards overview page. Terms of use are paraphrased and
linked, not quoted; read the linked page before relying on a line.

**How it was checked.** Four research agents read each leaderboard page, the host's robots.txt, the site's terms and the dataset
licence (one request per page, no logins, no downloads). `scripts/check_robots.py` then checked robots.txt for 23 leaderboard
hosts again, and six of the terms pages (KITTI, Waymo, WildDash, Mapillary, Kaggle, Cityscapes) were fetched again and searched
for the ban wording; five contained it, Kaggle's page only loads with JavaScript (two agents read it in a browser, the wording
was not re-checked). Everything else is the agents' reading and was not re-verified.

**What counts as explicit.** A sentence in the site's terms (or the dataset licence) that forbids automatic reading, scraping,
robots or republishing of the site's content, or a `Disallow` for the leaderboard path in robots.txt. "No explicit ban found"
means those pages were read and none said so; it is not permission. A dataset licence that only restricts commercial use or
redistribution of the dataset is not counted as a ban on reading a leaderboard.

## 1. Explicit ban (6 hosts)

| Source | What bans it | Where |
|---|---|---|
| KITTI (all benchmarks: detection, tracking, stereo, flow, depth, odometry, semantics) and KITTI-360, same host | The terms forbid automatic reading and copying of the sites' data by software or scripts (section 7.2.1) and copying or republishing any site material without written permission (section 5.1). robots.txt is missing. | cvlibs.net/datasets/kitti/terms_of_service.php (KITTI-360 has the same text) |
| Waymo Open Dataset challenges (detection, tracking, motion, sim agents, occupancy and flow, pose, end-to-end) | The web terms of service forbid data mining, robots and scraping of the services, ignoring robots.txt, and copying or displaying portions of them. robots.txt itself does not disallow the challenge pages. The Open Dataset terms only forbid bulk or automated entries (submissions). | waymo.com/terms |
| Kaggle (Lyft 3D detection and motion prediction competitions) | The terms of use forbid crawling, scraping or spidering any page or data of the service, manual or automated. The competitions ended in 2019 and 2020. | kaggle.com/terms (JavaScript only) |
| MOTChallenge archive (MOT15/16/17/20, MOTS, and TAO, which is only listed there) | robots.txt disallows the whole host. The site says the service is discontinued. No terms sentence, and the site itself offers CSV downloads. | motchallenge.net/robots.txt |
| WildDash (WD1, WD2) | The site disclaimer forbids copying, distributing or publishing any part of the site without prior written consent; the data licence forbids redistributing the meta-data. No bot clause. | wilddash.cc/disclaimer, wilddash.cc/license/wilddash |
| Mapillary (Vistas, Metropolis) | The terms of use forbid automated access, data mining, robots and ignoring robots.txt. Moot for now: no official leaderboard was found for either dataset. | mapillary.com/terms |

## 2. Unclear (the text does not settle it, or could not be read)

| Source | Why unclear |
|---|---|
| Cityscapes (pixel, instance, panoptic, 3D) | The registered-user terms forbid software that may interfere with the portal and making portal contents available to third parties; scraping and republishing results are not named. The result tables did not appear without JavaScript. |
| EvalAI-hosted boards: Argoverse 1 and 2 (motion forecasting, tracking, detection, scenario mining, occupancy), nuPlan, Occ3D, OpenLane-V2 2023, UrbanLaneGraph, Argoverse-HD | EvalAI's own terms of service could not be found or read (the docs page is empty, the site is a JavaScript app, /robots.txt returns the app page). Each challenge has its own terms tab that could not be read. EvalAI has a public REST API. |
| Codabench and CodaLab (SemanticKITTI single, multi, panoptic, 4D, moving objects, completion; ONCE test board; BDD100K MOT/MOTS) | The platform terms say content belongs to the organisers and may not be reproduced without consent, and ban unreasonable traffic; they do not name scraping. Codabench answers scripted clients with a proof-of-work bot check. The legacy CodaLab pages are frozen. |
| BDD100K | The official sites could not be loaded (down, expired certificate); only the near-empty CodaLab boards were read. |
| DAIR-V2X, V2X-Seq, Rope3D | The host (thudair.baai.ac.cn) could not be reached at all. |
| IDD | The dataset licence is shown only after login; the leaderboard has no terms. |
| Bench2Drive | The README table is CC BY-NC-ND (no derivatives); GitHub's acceptable-use policy explicitly allows research use of public information. |
| CommonRoad | No terms page; the public API returns per-user names and institutions (personal data). |
| NAVSIM, DriveLM (Hugging Face Spaces) | Hugging Face's terms have no scraping sentence; the data comes from an undocumented endpoint of the competition app; rules say entries without open code are removed after about six months. |
| Argoverse 2 planning, LingoQA, DriveBench, UA-DETRAC | No official leaderboard exists or is reachable. |

## 3. No explicit ban found

| Source | Notes |
|---|---|
| nuScenes (detection, tracking, prediction, lidar segmentation, panoptic) and nuPlan | robots.txt allows everything. The dataset terms say data derived from the datasets, including tables and charts, is also subject to them (non-commercial). This is the source the project already uses. |
| Argoverse 2 scene flow (sceneflow.argoverse.org) | No terms on the page, no robots.txt; asks for citation. Already used by the project. |
| ONCE (own static results page) | Dataset terms forbid redistributing the dataset, nothing on results. |
| CARLA Leaderboard 1.0 and 2.0 | Frozen; the page reads four static JSON files. The terms only cover participation and misuse of the evaluation infrastructure. |
| SegmentMeIfYouCan (RoadAnomaly, RoadObstacle) | Static JSON file behind the page; no terms. |
| View-of-Delft | Three submissions on the detection board; the licence forbids distributing the dataset, not reading results. |
| MAN TruckScenes (Hugging Face Space), DSEC, Boreas, ACDC | Results are drawn by JavaScript from undocumented endpoints; no terms sentence on automation. Entry counts unknown. |
| TUMTraf-V2X | A static table of about 9 rows on the project page. |

## 4. No official leaderboard

A2D2, Zenseact Open Dataset, SemanticPOSS, SurroundOcc, OpenOccupancy, OpenLane (v1), SemanticSTF, PandaSet, nuImages, RADIal,
K-Radar, aiMotive, V2V4Real, OPV2V, CODa, TJ4DRadSet, Astyx, DrivingStereo, the Foggy datasets, ApolloScape (site gone).

## Gaps

- EvalAI's terms of service: not found. This decides about a third of the boards above.
- Pages that only render with JavaScript were read in a browser by some agents and not at all by others; entry counts for those are unknown.
- Some agents requested a page twice (a summary fetch, then the raw HTML). No dataset files, APIs or logins were requested.
