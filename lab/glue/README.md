# Glue · Reproducible study

[Mathematical preprint](PAPER.md) · [Typeset PDF](https://github.com/seagrady22/prism/releases/download/v0.21.0b1/Glue-Prism-0.21.0b1.pdf) · [User guide](../../docs/glue.md) · [Protocol](PROTOCOL.md) · [Expected results](counts.json)

**Can a successful system still need another question?** Two systems can agree on every example so far and disagree about what to check next. This study separates questions about the intended rule from measurements of a particular record.

Use Python 3.10 or later and the source at tag `v0.21.0b1`. From the repository root, run the following in a clean virtual environment.

```sh
python -m pip install --no-deps prism-tokens==0.21.0b1
python lab/glue/reproduce.py > observed.json
python -c "import json; assert json.load(open('observed.json')) == json.load(open('lab/glue/counts.json'))"
python lab/glue/check_counts.py
```

The calculation uses no network or third-party packages. You can also build from this checkout with `python -m pip install --no-deps .` in place of the released wheel.

- [induce.py](induce.py) derives formulas from exhaustively labeled short recordings. The two objectives and arithmetic grammar are supplied.
- [reproduce.py](reproduce.py) checks the endpoint rules, the supplied multi-run generalization, constructive witnesses, minimum question sets and adaptive policies. It generates all inputs in memory, except for the synthetic [sensor table](sensors.ac). It never loads the expected counts.
- [check_counts.py](check_counts.py) recomputes two counting identities independently and checks the recorded totals.
- [history.ac](history.ac) provides only the two cases in which the readings agree. Try the distinction below.

```sh
prism glue ac lab/glue/history.ac --discover --family receiver --revision one --authority bench > request.json
prism glue plan request.json
prism glue witness 1
prism glue window 11 5 --zeros 3 7 --runs 2
```

The experiments count hypotheses and observations. They measure no physical sensors and call no language models. The results provide no estimate of inference time saved on other tasks.
