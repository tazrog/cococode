# Licenses

CocoCode's own source is under the MIT license (`LICENSE`), except as follows.

- `coco/hirestxt`: the hi-res text screen for CMOC, in the public domain (see its README).
- `coco/lib/libfujinet-coco.a`: fujinet-lib of the FujiNet project, prebuilt for the CoCo, under the GPL version 3
  (`LICENSES/GPL-3.0.txt`). Its source: https://github.com/FujiNetWIFI/fujinet-lib
- The compiled CoCo program (`build/template.bin`, in the installer and on every disk it makes) contains fujinet-lib, so as a
  whole it is under the GPL version 3. Its source is `coco/`, here and in the installer; `make` builds it with CMOC.

Not in this package, and fetched only when the user agrees: Ollama (MIT license, github.com/ollama/ollama) and the model
Qwen2.5-Coder (ollama.com/library/qwen2.5-coder; the 7B has the Apache 2.0 license, the 3B Qwen's research license).

The CoCo's ROMs and the Tandy manuals are not in this package. CocoCode uses copies that the user has.
