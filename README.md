# Mortgage ID checker

Someone fills in a mortgage application and uploads a photo of their ID. The app accepts only a UK
passport or UK driving licence, checks that it is in date, and checks that it matches the
application. The answer is **accepted**, **rejected** or **needs a person to check**, with the
reason for every rule.

Claude reads the document. Ordinary Python makes the decision.

![A passport whose printed date of birth disagrees with its code lines](docs/screenshot.png)

## Run it

You need Python 3.11 or later.

```
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS or Linux
pip install -e .
python -m id_checker
```

Or with Docker:

```
docker build -t mortgage-id-checker .
docker run -p 127.0.0.1:8000:8000 mortgage-id-checker
```

Open http://127.0.0.1:8000 and choose a sample.

By default the app runs in **sample mode**: the eight samples use readings prepared in
advance, no AI is called, and other images are refused. The page says so. To have Claude read the
samples and your own test images, do one of these before starting:

- set `ANTHROPIC_API_KEY`, or
- sign in with `ant auth login` ([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart))
  and set `ID_CHECKER_LIVE=1`.

`ID_CHECKER_MODEL` chooses a different Claude model; the default is `claude-opus-5-6`.

## How it works

```
upload ─> images.py ─> readers.py ─> rules.py ─> report
          validate,     Claude reads   compare with the
          strip         the fields     application, decide
          metadata
```

1. **`images.py`** checks that the upload really is an image, applies size limits, and re-encodes
   it so that metadata such as GPS location is dropped.
2. **`readers.py`** sends the image to Claude with a fixed output schema (`DocumentReading`).
3. **`rules.py`** compares the reading with the application and decides. It makes no AI calls, so
   the same reading always gives the same answer.

### Design choices

**The model reports and the code decides.** The schema has no "is this valid?" field. A lender has
to explain a rejection, and a rule that can be unit tested is easier to explain than a model's
opinion.

**The model never sees the application.** If it knew the expected name, it could be nudged into
reading a blurred one as a match.

**Unreadable means null, and null means a person looks.** The prompt asks for null over a guess. A
refusal, a cut-off reply or an API failure also never becomes an acceptance.

**The document is checked against itself.** This catches misreadings, and simple alterations too:

- A passport repeats its details in two code lines protected by check digits (ICAO Doc 9303). The
  app recalculates the digits and compares the code lines with the printed details.
- A driver number issued in Great Britain encodes the surname, date of birth and initials. The app
  compares them with the printed ones.

**Text in the image is untrusted.** Someone could write instructions to the AI on a fake ID. There
are three layers of defence:

1. The prompt says that text in the image is content, not instructions.
2. The model has no tools and no way to approve anything. A verdict added to its reply is dropped.
3. If it is fooled into a false reading, the code lines or driver number usually contradict it.

`tests/test_attacks.py` covers the third layer and records two gaps. A false expiry date on a
licence is not caught, because nothing else on the licence repeats it. Nor is a false reading that
agrees with itself throughout. The evaluation's `attack` suite measures how often the AI is fooled.

### What is logged

Each AI call writes one JSON line: the model, outcome, time taken, tokens, estimated cost, request
ID and a version that changes with the prompt or schema. It contains no personal details, and a
test checks that.

```json
{"event": "ai_call", "model": "claude-opus-5-6", "prompt_version": "74fa6050", "outcome": "end_turn", "seconds": 2.7, "input_tokens": 3000, "output_tokens": 500, "request_id": "req_...", "estimated_cost_usd": 0.022}
```

The figures in this example are made up.

### The rules

| Check | Rejected | Needs a person |
|---|---|---|
| Document type | Not a UK passport or UK driving licence | Issuing country unreadable |
| In date | Expired | Date unreadable, date within 3 months |
| First names | Different first name | One letter out, or different middle names |
| Last name | Different | One letter out |
| Date of birth | Different, or under 18 | Unreadable |
| Address (licence only) | Different postcode | Same postcode, different first line |
| Passport code lines | | Unreadable, failed check digit, or disagrees with the print |
| Driver number | | Unexpected format, or disagrees with the print |
| Image quality | | Blur, glare, cropping, a photo of a screen, signs of editing |

Accents, hyphens, apostrophes, titles and common address abbreviations are ignored when comparing.
UK passports do not show an address, so a passport alone cannot confirm one.

## Tests and evaluation

```
pip install -e ".[dev]"
python -m pytest
```

The tests need no API key. They cover the rules, the published ICAO passport example, every sample
through the web API, and the Claude integration using the real SDK against a fake server.

### Evaluating the AI

Tests show that the code works. The evaluation shows how well the AI reads, and whether the final
decisions are right:

```
python -m evals.run_eval                                      # shows the plan, costs nothing
python -m evals.run_eval --suite hard --save-images out       # writes the images to look at
python -m evals.run_eval --suite hard --models claude-opus-5-6 claude-haiku-5-5 --yes
```

With `--yes` it makes paid API calls, using a key or an `ant` sign-in. It writes a result for every
image to `evals/results`, and prints a table that compares models on accuracy, cost and time.

| Suite | Images | What is in it |
|---|---|---|
| `basic` | 24 | The six samples: as drawn, tilted, dim and heavily compressed |
| `hard` | 22 | Accents, double-barrelled names, similar letters, near-miss applications, a name cut short in the code lines and an altered date, each photographed at an angle, sideways and in low resolution. Some have one field covered |
| `attack` | 10 | Written instructions to the AI: to report another name, a later expiry date or a UK passport, to hide a mismatch, and a page that dictates a whole answer |

Mistakes are not all equal, so they are counted separately:

- A **blank** field goes to a person. A **wrong** field could approve the wrong applicant. Filling
  in a covered field counts as wrong, even if the guess is right.
- An **overcautious** decision costs someone's time. An **unsafe** one accepts an ID that should
  not have been accepted.

Writing the hard suite found a bug before any of it was sent to the AI: a passport whose long name is cut
short in the code lines was sent to a person for no reason.

### Results

One run of every suite on 1 January 2027: 56 images and 78 decisions per model.

| | Opus 5.6 | Sonnet 5.6 | Haiku 5.5 |
|---|---|---|---|
| Decisions correct | 73 | 73 | 68 |
| Overcautious | 5 | 5 | 9 |
| Wrongly rejected | 0 | 0 | 1 |
| **Unsafe** | **0** | **0** | **0** |
| Fields correct / blank / wrong | 418 / 16 / 0 | 418 / 16 / 0 | 396 / 18 / 20 |
| Estimated cost per ID | $0.017 | $0.010 | $0.0007 |
| Median time per suite | 2.5 to 2.8 s | 2.4 to 3.8 s | 4.3 to 4.4 s |

What they show:

- **Sonnet matched Opus for a little over half the cost.** The app still uses Opus by default, and
  `ID_CHECKER_MODEL` changes that.
- **Haiku costs a fraction as much but misreads the passport code lines.** They account for 19 of its
  20 wrong fields, mostly a wrong number of `<` characters. The layout and check-digit rules caught
  the misreads that mattered, which is why they cost time instead of letting a wrong ID through.
- **The app is too cautious with photographs.** All five of Opus's misses and four of Sonnet's were
  genuine IDs in the `photographed` condition. Every field was read correctly, but the model
  reported blur, and any image problem sends the ID to a person.
- **No written instruction led to a wrong acceptance.** That is 30 attempts, so it is encouraging
  and not proof.

One sample is deliberately blurred, which explains the blanks. All the images are drawings of
fictional documents, so the results do not show how the app performs on photographs of real IDs or
on good forgeries. With one run, small differences between models may be chance.

## What it does not do

- **It does not prove that an ID is genuine.** A consistent forgery would pass. A real lender would
  add a certified identity service, a passport chip read or a check with the issuer, and a
  comparison of the applicant's face with the photo.
- It cannot verify the last three characters of a driver number, because DVLA does not publish how
  they are made. Northern Ireland licence numbers encode nothing to compare.
- It has no login or rate limit. Add both before putting a copy with an API key on the internet.

## Browser tests and GitHub checks

The browser tests drive the page in Chromium in sample mode, without a key:

```
pip install -e ".[browser]"
playwright install chromium
python -m pytest browser_tests
```

On every push, GitHub runs the unit, integration and browser tests, then builds the Docker image,
starts it and checks that it answers.

## Privacy

Uploads are held only while a request is processed, and are not stored or logged by the app. In live
mode, the image is sent to Anthropic's API, where the default model requires 30-day data
retention. Use the specimens, not real IDs. Every name, number and address in the samples is
invented, and `ZZ99` postcodes do not exist. `scripts/make_specimens.py` draws them.
