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

**Text in the image is untrusted.** The model has no tools and can only fill in the schema, so
instructions written on a fake document cannot approve it directly.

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
| In date | Expired | Date unreadable |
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
python evals/run_eval.py
```

The tests need no API key. They cover the rules, the published ICAO passport example, every sample
through the web API, and the Claude integration using the real SDK against a fake server.

`run_eval.py` does need a key or an `ant` sign-in, and makes 24 paid calls. It has Claude read six
specimens in four conditions (as drawn, tilted, dim and heavily compressed) and counts missing and
wrong values separately, because a wrong value is the more dangerous mistake.

Results of one run with `claude-opus-5-6` on 1 January 2027:

| | Correct | Left blank | Wrong |
|---|---|---|---|
| Fields read (24 readings, 8 fields each) | 175 | 17 | 0 |
| Final decisions | 32 | 0 | 0 |

One specimen is deliberately blurred, and a blank is the right answer for a field that cannot be
read.

This is a small test on clean drawings of fictional documents. It does not show how the app
performs on photographs of real IDs or on good forgeries.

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
