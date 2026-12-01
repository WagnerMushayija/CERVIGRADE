# CerviGrade

A web application that grades the severity of abnormal cells in microscope photographs of Pap smears, for
screening support in settings with few pathologists. A YOLO11n detector finds the cells, an EfficientNetB0
classifier grades each one on the six-class Bethesda scale, a Grad-CAM heat map shows where the model looked,
and a clinician confirms or corrects every result. Pictures that are not Pap smear photographs are refused
before they reach the grader.

**CerviGrade is decision support. It does not replace a pathologist's diagnosis and it is not a medical device.**
It was built and tested as a capstone research prototype (African Leadership University, BSc Software
Engineering, student Wagner Mushayija, supervisor Marvin Ogore). Section 10 lists what it cannot do.

Links: [technical report](https://drive.google.com/file/d/1jSo5MI7DB4pnNtziff3Bji0knO4XzdOv/view?usp=drive_link) |
[walkthrough video](https://vimeo.com/1241283737) |
hosted copy: http://4.222.184.40:8000/app (plain HTTP, and only while the Azure virtual machine is switched on).

---

## 1. For moderators: the quickest way to see it work

**Option A, the hosted copy (nothing to install).** Open http://4.222.184.40:8000/app. If it does not load, the
virtual machine is switched off to save credit, so use option B. Sign in with the accounts the author gave you
with the submission, or make your own on the local copy as shown in section 4.

**Option B, run it on your own computer (about 10 minutes).** You need Python 3.11 (3.9 to 3.12 work with
TensorFlow 2.17) and Git. Nothing else, and no dataset: the two trained models are in `models/`.

    git clone https://github.com/WagnerMushayija/CERVIGRADE.git
    cd CERVIGRADE
    python -m venv .venv
    .venv\Scripts\activate            (Windows)     or     source .venv/bin/activate    (macOS, Linux)
    pip install -r requirements.txt
    cd src/app/backend
    uvicorn main:app --port 8000

On the first start the app creates one administrator, `admin@alustudent.com`, and prints a random password in
the terminal. Copy it then, because it is shown once. To choose the password yourself, set
`CERVIGRADE_ADMIN_PASSWORD` before starting. Then open http://localhost:8000 (open it through the server, not by
double-clicking the HTML file, because the page loads its scripts as modules).

To try the three roles quickly, stop the server and run, from `src/app/backend`:

    python cli.py seed-demo

This creates `tech.demo@alustudent.com` (technician) and `clin.demo@alustudent.com` (clinician), both with the
password `demo-password-1`. Change or deactivate them after trying the page.

**What to try**

1. Sign in as the technician, open New check, type a patient code (a pseudonym such as `P-001`, never a name) and
   upload one or more microscope photos. A photo of a full field takes a few minutes on a laptop CPU, because the
   detector scans the photo and the classifier grades every cell it finds. The time is printed in the terminal.
2. Open the result. You see the headline grade and tier, the cells the detector boxed, the cell that decided the
   result, and a notice when the result is low confidence. Click a box to see how that cell was graded and ask for
   its Grad-CAM heat map.
3. Upload a picture that is not a smear (a car, a face, a flat grey image). It is refused with a message and no
   grade. This is the input check, section 5.
4. Sign in as the clinician. Confirm, correct or undo the grade of a photo. Sign in as the administrator to see all
   records, manage users and see how often clinicians agreed with the tool.

A public CRIC photo makes a good test input. Download one from the CRIC dataset
(`python src/preprocessing/download_cric_dataset.py`, or any field photo of a stained Pap smear).

---

## 2. What is in this repository

| Path | What it holds |
|---|---|
| `src/app/backend/` | The FastAPI backend. `routers/` endpoints, `services/` the model side, `models/` and `repositories/` the database, `core/` settings, passwords, tokens and the institution rule, `tests/` the automated tests. |
| `src/app/frontend/` | The web page: `index.html`, `css/styles.css` and plain JavaScript modules in `js/`. |
| `models/` | The two trained models the app loads: `efficientnetb0_cric_retrained.keras` (the grader, 17 MB) and `stage2_severity_oversampled_best.pt` (the cell detector, 5 MB). `ood_stats.npz`, the statistics for the second input check, goes here too (section 5). |
| `notebooks/` | Every Kaggle notebook that prepared the data and trained or tested a model, in the order of the work. `notebooks/README.md` says which notebook answers which question. |
| `src/evaluation/` | Scripts that measure the finished pipeline: Mendeley photos, the input check, and the fitting of the input check's statistics. |
| `src/preprocessing/` | The script that downloads the CRIC dataset. |
| `docs/` | The proposal, the scope table, the experiments log, the cheat sheet on how the app works, and the Mendeley test results. |
| `deploy/` | `setup_vm.sh` (set up a fresh Ubuntu server) and `update_server.ps1` (send new code to it). |
| `data/` | Empty on purpose. Datasets are downloaded, not stored in git. |

Where to find the important things in the code:

| Question | Where |
|---|---|
| Where is the grade predicted? | `src/app/backend/services/classifiers.py`, `EfficientNetClassifier.predict` |
| Where are the cells found? | `src/app/backend/services/pipeline.py`, `CellDetector.find_cells` |
| What runs a whole photo, and how is the photo's result decided? | `services/pipeline.py`, `FieldPipeline.analyze` |
| Where is a picture refused before grading? | `services/validation.py` (layer 1) and `services/ood.py` (layer 2), called from `FieldPipeline.analyze` |
| What starts grading when a photo is uploaded? | `routers/slides.py`, the `POST /slides` endpoint |
| Heat map and the clinician's decision | `routers/predictions.py` (`/cam` and `/feedback`) and `services/gradcam.py` |
| Database tables and queries | `models/` (six tables) and `repositories/` |
| Passwords, tokens, the email rule | `core/security.py` and `core/institution.py` |

---

## 3. How a photo is graded

1. The technician uploads photos for a patient code (a pseudonym).
2. **Input check.** Layer 1 and layer 2 (section 5) decide whether the picture can be graded at all.
3. A YOLO11n detector slides a 224-pixel window across the photo (step 112, confidence 0.25, overlap merge 0.5) and
   boxes every cell it finds. Photos of 400 pixels or less on both sides skip the detector and are graded as one cell.
4. Each box is cut out as a 200 x 200 crop, resized to 224 x 224, and the EfficientNetB0 classifier gives it one of six
   grades: Negative, ASC-US, LSIL, ASC-H, HSIL, SCC. The grades also sit in three tiers: negative, low, high.
5. A cell counts if it is Negative or the classifier is at least 90% sure. The photo's result is the most serious
   counted grade. If a cell that did not count is more serious than that result, or the result's confidence is under
   0.60, the photo is flagged for a closer look.
6. A clinician confirms, corrects or undoes the grade. A slide's result is its most serious finding, using the
   clinician's decision where there is one.

How the data, database and endpoints fit together: `docs/How_CerviGrade_Works.md`.

---

## 4. Running it, accounts and roles

Run commands from `src/app/backend` unless stated.

| Task | Command |
|---|---|
| Start the app | `uvicorn main:app --port 8000` (add `--reload` while developing) |
| Swagger docs | http://localhost:8000/docs |
| List users | `python cli.py list-users` |
| Add a user | `python cli.py create-user <email> "<Full name>" <technician\|clinician\|admin> <password>` |
| Reset a password | `python cli.py reset-password <email> "<new password>"` |
| Demo accounts | `python cli.py seed-demo` |

Three roles. A lab technician registers a patient code and uploads photos. A clinician confirms or corrects each
grade. An administrator manages users, patient records and slides, and sees the agreement between clinicians and
the tool. There is no public sign-up, and only `@alustudent.com` addresses are accepted, both when an account is
added and when someone signs in (`CERVIGRADE_EMAIL_DOMAINS` changes this). Passwords are salted and hashed with
PBKDF2-SHA256. Records live in `app_data/` at the repository root (a SQLite file and the uploaded images, not in
git). Delete that folder to start fresh.

To show the app to someone else from your own computer for a demo, a free tunnel works
(`cloudflared tunnel --url http://localhost:8000`). Use a strong admin password and public images only while it is open.

---

## 5. The input check (refusing pictures that are not smears)

At the defence a picture of a car was given a grade, because the grader always picks one of six classes and never
learned that a picture can be none of them. Every image now passes two checks before it is graded.

**Layer 1, basic image check** (`services/validation.py`, needs no model). The picture is refused, with the reason
in plain words, when it is smaller than 64 pixels on the shorter side, almost one flat colour, too dark, almost
white, or without colour. The limits can be changed with `CERVIGRADE_MIN_SIDE`, `CERVIGRADE_FLAT_STD`,
`CERVIGRADE_DARK_MEAN`, `CERVIGRADE_WHITE_MEAN` and `CERVIGRADE_GREY_SAT`.

**Layer 2, feature distance** (`services/ood.py`). For each cell the grader's 1,280 numbers just before its last
layer are compared with the six grade groups of training cells (Mahalanobis distance, Lee et al., 2018). A cell
beyond the limit is called unfamiliar, is set aside and is never counted. The limit is the 99th percentile of the
distances of CRIC validation cells that were not used to fit the groups. A photo is refused when half or more of
its cells are unfamiliar (`CERVIGRADE_OOD_REJECT_SHARE`, default 0.5), and a small image graded as one cell is
refused when that cell is unfamiliar.

Layer 2 needs one file, **`models/ood_stats.npz`**. Without it the server still runs, with layer 1 only, and says
so in the terminal. `GET /health` shows what is active under `input_check` (`feature_gate: true` when layer 2 is on).
To make the file:

1. Open `notebooks/06_input_check/input_check_gate.ipynb` on Kaggle (internet on, no GPU needed). Add as inputs the
   CRIC crops dataset, the Mendeley dataset and a dataset of pictures that are not smears (for example cars), and edit
   `NOT_SMEAR` in the second cell.
2. Run all cells. The notebook fits the gate on the CRIC training slides, sets the limit on the validation slides,
   and prints how many CRIC test cells it would wrongly flag and how many Mendeley photographs and other pictures
   the finished pipeline accepts or refuses.
3. Download `ood_stats.npz` from the notebook output, put it in `models/`, restart the server.

The same steps from a terminal, in `src/app/backend`:

    python ../../evaluation/fit_ood_gate.py --cric-cropped <CRIC_cropped folder> --out ../../../models/ood_stats.npz --other <folder of non-smear pictures>
    python ../../evaluation/input_gate_check.py --smear "Mendeley=<folder>" --other "Cars=<folder>"

The check guards against obvious misuse. It does not make a graded result correct.

---

## 6. Tests

| Suite | Count | What it needs | Command |
|---|---|---|---|
| Unit tests | 67 | No model files. They use a placeholder classifier on purpose. A few seconds. | `python -m pytest tests -q --ignore=tests/e2e` |
| Browser tests | 12 | A running server and Chromium (Playwright). One test per rule of the three roles, plus the refusal of a non-smear picture. | see below |

Unit tests need the packages in `requirements-dev.txt` (they include TensorFlow and PyTorch, which are large):

    pip install -r requirements-dev.txt
    cd src/app/backend
    python -m pytest tests -q --ignore=tests/e2e

Browser tests. Start the server on a scratch data folder (with `CERVIGRADE_ALLOW_PLACEHOLDER=1` if you want to run
without the model files), then in a second terminal:

    python -m playwright install chromium
    set CERVIGRADE_E2E_URL=http://localhost:8000
    set CERVIGRADE_E2E_ADMIN_PASSWORD=<the admin password>
    python -m pytest tests/e2e -v

If the server runs the real models with layer 2 on, set `CERVIGRADE_E2E_PHOTO` to the path of one real smear photo,
because the made-up picture the test would otherwise upload is rightly refused by the feature gate.

Last run: 67 unit tests passed in under 10 seconds, 12 browser tests passed in about 20 seconds; statement coverage
of the application code was 47%. The routers are covered by the browser tests, whose coverage is not measured.
Grad-CAM has no automated test (it was checked by eye and by a deletion test).

---

## 7. Data, models and notebooks

Nothing here needs to be downloaded to run the app. It is needed only to retrain or to re-run the notebooks.

| Dataset | What it is | How it is used |
|---|---|---|
| CRIC (Rezende et al., 2021) | 400 conventional Pap smear field images, 11,534 cells, six Bethesda classes, one point per cell | Main training and test set for the grader, split 70/15/15 by slide. Also trains the detector. |
| SIPaKMeD (Plissiti et al., 2018) | 4,049 single-cell images in five cell types | Stage 1 of the grader (teach cell shapes) and stage 1 of the detector. |
| Mendeley LBC (Hussain et al., 2020) | 963 liquid-based cytology photographs, four classes | Never used for training. Only tests the finished pipeline on another laboratory's photos. |

How they flow through the notebooks and models (the report's Figure 3.2): the data acquisition notebook
(`01_data`) downloads CRIC and SIPaKMeD and cuts CRIC into 200 x 200 crops split by slide. Stage 1 trains the
EfficientNetB0 head on SIPaKMeD. Stage 2 fine-tunes the whole network on the CRIC crops (three seeds) and saves
`efficientnetb0_cric_retrained.keras`. The detector notebook (`03_detector`) makes boxes by segmentation (no hand
labelling), trains YOLO11n in two steps and saves `stage2_severity_oversampled_best.pt`. Both files are in `models/`.
`04_pipeline_tests` runs the finished pipeline on CRIC slides and on Mendeley photos.

| If you want to know about | Open |
|---|---|
| Where the datasets came from, class counts, the split | `notebooks/01_data/CerviGrade_Dataset_Acquisition_Kaggle.ipynb` |
| Stage 1 on SIPaKMeD | `notebooks/02_classifiers/CerviGrade_Training_Phase2_Kaggle.ipynb` |
| The final grader (stage 2, three seeds) | `notebooks/02_classifiers/cnn_retrain_three_seeds.ipynb` |
| PLIP, attention head, undersampling, five-fold | `plip_linear_probe`, `cnn_attention_tuning_kfold`, `cnn_undersampling` in `02_classifiers` |
| How the boxes were made, detector training | `notebooks/03_detector/bounding_boxes_and_detector_training.ipynb` |
| Detector and grader together, and on Mendeley | `notebooks/04_pipeline_tests/` |
| The input check on real images | `notebooks/06_input_check/input_check_gate.ipynb` |
| Every experiment with its result | `docs/Experiments_Log.md` |

---

## 8. Results in brief

These are the numbers reported in the final report (read it for the method and the caveats).

- On 1,723 held-out CRIC cells, EfficientNetB0 reached weighted F1 0.826 (target 0.75). Over five slide-grouped folds,
  pooled accuracy was 0.781, weighted F1 0.780 and macro F1 0.590.
- The rare grades are weak. SCC recall was 0.70 on the fixed test split (34 cells) and 0.491 pooled (79 of 161); the
  report gives precision, recall and F1 for every grade.
- On 60 CRIC test slides the full pipeline kept all 11 healthy slides healthy and flagged 14 of 15 serious slides.
- On 40 photographs from another laboratory (Mendeley) the pipeline gave the exact grade once in 40, kept no healthy
  photo healthy, and stayed confident. The pipeline did not transfer. This is the main limit of the work.
- The input check was added after the defence. Its logic is covered by tests. Its refusal rates on real images come from
  `notebooks/06_input_check/input_check_gate.ipynb` and are in Section 4.3.9 of the report.

---

## 9. Panel feedback and where it was handled

| Panel point | What changed | Where |
|---|---|---|
| What the approach adds over existing models | The report states what the project adds and does not claim a higher score. No head-to-head benchmark was run (future work). | Report 2.6, 4.4, 5.4, 5.6 |
| A car picture was graded | Two-layer input check, refusal messages, notice on the upload page | `services/validation.py`, `services/ood.py`, `services/pipeline.py`, report 3.4.6 and 4.3.9 |
| Evaluation too thin | Precision, recall and F1 for every grade, confusion matrix, input check measured on other laboratories' photos and non-smear pictures | Report 3.2.4, 4.3.2, 4.3.9 |
| Not tested with stakeholders, must not replace diagnosis | Decision-support statement in the report, the README and the upload page. The practitioner study was not run (design in report Appendix C). | Report Abstract, 1.5, 5.3, 5.4 |
| How the Kaggle dataset is used | Data flow figure and lookup from datasets to notebooks to model files | Report 3.2.1, Figure 3.2, section 7 above |

---

## 10. Limits

- Trained and tested on one dataset (CRIC) with slide-level splits, not patient-level. The SCC test set has 34 cells.
- Did not transfer to another laboratory's photographs (Mendeley). A deployment would need photographs from the target setting.
- The input check refuses pictures far from the training cells. It cannot tell a good smear from another laboratory
  that happens to lie close to them, and it cannot tell a correct grade from a wrong one.
- No head-to-head benchmark against a published model, no test with pathologists or laboratory technicians, and no
  independent multi-laboratory test set. These are listed as future work in the report.
- The hosted copy runs on one small virtual machine over plain HTTP with no database backup. Do not put real patient
  data in it.
- Browser tests ran on Chromium only.

---

## 11. Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `CERVIGRADE_DATA` | `app_data/` | Where the database and uploads are kept |
| `CERVIGRADE_ADMIN_PASSWORD` | random, printed once | First administrator's password |
| `CERVIGRADE_ADMIN_EMAIL` | `admin@alustudent.com` | First administrator's email |
| `CERVIGRADE_EMAIL_DOMAINS` | `alustudent.com` | Allowed email domains, comma separated; `*` turns the rule off |
| `CERVIGRADE_ORIGINS` | empty | Other websites allowed to call the API |
| `CERVIGRADE_MODEL` / `CERVIGRADE_DETECTOR` | files in `models/` | Use other weight files |
| `CERVIGRADE_DET_CONF` / `CERVIGRADE_CNN_SURE` | 0.25 / 0.9 | Detector cutoff, and how sure the grader must be for an abnormal cell to count |
| `CERVIGRADE_OOD_STATS` | `models/ood_stats.npz` | Statistics for input check layer 2 |
| `CERVIGRADE_OOD_REJECT_SHARE` | 0.5 | Refuse a photo when this share of its cells is unfamiliar |
| `CERVIGRADE_MIN_SIDE`, `_FLAT_STD`, `_DARK_MEAN`, `_WHITE_MEAN`, `_GREY_SAT` | 64, 2, 40, 250, 8 | Layer 1 limits |
| `CERVIGRADE_ALLOW_PLACEHOLDER` | off | Start with a labelled placeholder instead of the real model (used by the tests only) |

The app refuses to start if a model file is missing or cannot be loaded, unless the placeholder is switched on, so it
never returns made-up grades by accident.

## 12. Hosting on Azure

`deploy/setup_vm.sh` sets up a fresh Ubuntu 22.04 server (Python environment, the app as a service on port 8000).
`deploy/update_server.ps1` sends new code to it. The author's VM is `cervigrade`; the unit tests can be run on it from the
Azure portal under Operations, Run command, RunShellScript. A full photo needs about 2.3 GB of memory with both models
loaded, so use a machine with at least 4 GB.

## 13. Licence

See `LICENSE`. The three datasets keep their own licences; cite them if you reuse them.
