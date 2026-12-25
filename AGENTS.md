# Notes for agents and contributors

LabConstrictor-QuPath is the QuPath 0.7 extension that runs the tools of installed LabConstrictor apps. How to build it and run the tests: [technical reference](docs/REFERENCE.md#build-from-source-and-test).

## Documentation

Each topic of the LabConstrictor ecosystem has exactly one owner page, and every other page links to it instead of copying it. The table of owners is in "Sources of truth" in [LabConstrictor-Site's AGENTS.md](https://github.com/CellMigrationLab/LabConstrictor-Site/blob/main/AGENTS.md).

- This repository owns the **QuPath guide**, `docs/user-guide.md`: what you need, the install steps, the menu path, the current version and the common problems. The site publishes it at <https://cellmigrationlab.github.io/LabConstrictor-Site/guides/qupath/>, so every link and picture in it must be an absolute address.
- `README.md` is a landing page: it gives one install line and links to the guide. It names no version of the extension.
- `docs/REFERENCE.md` holds the technical rules, the build and the tests. It links to the guide for installing and using the extension.
- When a release changes the current version, update it in `docs/user-guide.md` only.
- Write as the site does ([LabConstrictor-Site's DESIGN.md](https://github.com/CellMigrationLab/LabConstrictor-Site/blob/main/DESIGN.md)): sentence case, plain words, and link text that says where it goes.

## Before you say it is done

- Build with `./build.sh`, then run the [lint](docs/REFERENCE.md#lint) and the [GUI tests](docs/REFERENCE.md#gui-tests) your change touches. GitHub runs all of them on the pull request.
- The GUI tests change the QuPath installation they use. Give them a copy that you can throw away.
- Do not loosen a check or a test to make it pass. Say what you ran, and what you could not.

## Independent review

Before a change to code, checks, Actions, schemas, licences or what becomes public is merged, an agent
that did not write it reviews it. Start one without this conversation, or ask the owner to. Give it the
number of the pull request, and say what is unfinished on purpose. A corrected typo or an ordinary new
record does not need this.

If you are the reviewer:

- Follow this section as it is on `main`. Change nothing on GitHub; work in your own new copy.
- Read the change before you run it. If it comes from a stranger, run it only where there are no
  passwords or private files. Use invented data, and keep private details out of the report.
- Check that each claim in the description is true, and that the pull request points at `main`.
- Run the checks and builds on `main` and on the change, without steps that publish or write issues.
  Compare the results: the description must explain every difference.
- Try to break it: files that passed before, things people really do, mistakes, and tests that cannot fail.
- Look for private information that becomes public, permissions that are too wide, owners or licences
  that nothing confirms, and other places that need the same change.
- Report first in two plain sentences: is it safe, and what must the owner decide? Then the verdict
  (merge, merge after corrections, or do not merge) and the commit, and the problems, the most serious
  first: where, how you showed it, what happens because of it, and the smallest correction. Say what you
  only suspect and what you could not check. No remarks about style.

If you wrote the change, check each finding before you correct it; a reviewer can be wrong. Tell the owner
which ones you did not follow and why. Do not merge unless the owner asked you to.
