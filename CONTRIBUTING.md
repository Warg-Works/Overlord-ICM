# Working on Overlord

```
python3 -m unittest discover -s tests
python3 overlord/tooling/work.py affected --since origin/main   # the tests that a change reaches
python3 overlord/tooling/update.py --shipped .                  # after a change of Overlord's files; git add them first
```
