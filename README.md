# msys2-devtools

Tools for MSYS2 package maintainers

Repo server commands:

* `msys2-logstats`: Summarize Traefik JSON access logs from a file or stdin
* `msys2-logstats-report`: Write a Markdown report from a Traefik access log
* `msys2-repo-add STAGING`: Sign and publish staged packages and sources
* `msys2-repo-buildinfo`: Find packages by build-time dependencies, file contents, or DLL imports
* `msys2-repo-prune`: Find old packages and remove them after confirmation
* `msys2-repo-remove REPO PACKAGE...`: Remove package entries from a repository database
* `msys2-repo-remove-pending`: Review and apply pending package removals from packages.msys2.org
* `msys2-repo-sigstats`: Summarize package signatures by signing key
* `msys2-repo-ssh [COMMAND]`: Connect to the server and forward the GPG agent
* `msys2-repo-update-installer`: Publish an MSYS2 installer release
* `msys2-repo-verify`: Verify repository signatures and archive integrity

On the repo server, set `MSYS2_REPO_ROOT` to the absolute path of the published
repository. For example:

```bash
export MSYS2_REPO_ROOT=/srv/msys2repo
```

CI commands:

* `msys2-srcinfo-cache`: Maintains srcinfo data for all packages in a git repo
* `msys2-pypi-cache`: Maintains a pypi metadata cache for all packages
* `msys2-sbom`: Generate a SBOM file for all packages

Installation:

Install `msys2-repo-ssh` with `pip install msys2-devtools`. It runs on the
maintainer's machine and requires a POSIX environment, OpenSSH (`ssh`), and GnuPG (`gpgconf`).
Pass a remote command as one shell string, for example `msys2-repo-ssh 'printf hello'`.

Install optional command dependencies using package extras, for example:

* `pip install msys2-devtools[sbom]`

In addition there exists an `all` extra that installs all dependencies.
