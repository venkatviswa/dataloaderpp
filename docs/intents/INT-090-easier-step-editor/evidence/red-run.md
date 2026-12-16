# INT-090 red run

The new tests ran against the code before the change (Dec 16). Neither file could be collected: the presenter had no columns-at-a-step helper or draft preview, and the page had no column list or choice buttons.

```text
ERROR tests/unit/test_ui_prepare_editor.py
E   ImportError: cannot import name 'DRAFT_INCOMPLETE' from 'dataloaderpp.ui.prepare_view'
ERROR tests/gui/test_prepare_editor.py
E   ImportError: cannot import name 'ChoiceButtons' from 'dataloaderpp.ui.prepare_widgets'
```
