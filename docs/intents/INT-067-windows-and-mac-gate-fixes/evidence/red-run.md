# INT-067 red run

The five new tests run on the working tree before the fixes (the Connect view test with the old drag helper, in a copy of the file). All five fail.

```text
E           dataloaderpp.core.imports.ParquetInvalidError: The file is not a Parquet file DataLoader++ can read. Encrypted Parquet, partitioned datasets and files with no columns are not supported.
E           dataloaderpp.core.imports.ParquetInvalidError: The file is not a Parquet file DataLoader++ can read. Encrypted Parquet, partitioned datasets and files with no columns are not supported.
E       AssertionError: assert <TabFocusBehavior.TabFocusTextControls: 1> == <TabFocusBehavior.TabFocusAllControls: 255>
E        +  where <TabFocusBehavior.TabFocusAllControls: 255> = <enum 'TabFocusBehavior'>.TabFocusAllControls
E        +    where <enum 'TabFocusBehavior'> = Qt.TabFocusBehavior
E       assert <FocusPolicy.TabFocus: 1> == <FocusPolicy.StrongFocus: 11>
E         
E         Use -v to get more diff
E       assert 'Type' in ()
E        +  where 'Type' = <built-in method text of PySide6.QtWidgets.QListWidgetItem object at 0x7f3dd0275440>()
E        +    where <built-in method text of PySide6.QtWidgets.QListWidgetItem object at 0x7f3dd0275440> = <PySide6.QtWidgets.QListWidgetItem object at 0x7f3dd0275440>.text
E        +  and   () = targets_of('Company')
E        +    where targets_of = <dataloaderpp.ui.mapping_view.MappingPresenter object at 0x7f3dd04cf8c0>.targets_of
E        +      where <dataloaderpp.ui.mapping_view.MappingPresenter object at 0x7f3dd04cf8c0> = <dataloaderpp.ui.mapping_page.MappingPage(0x19a34960, name="mappingPage") at 0x7f3dd05208c0>.presenter
FAILED tests/unit/test_parquet_engine.py::test_a_file_wider_than_the_expression_limit_imports
FAILED tests/unit/test_parquet_engine.py::test_the_text_size_still_counts_every_column_of_a_wide_file
FAILED tests/gui/test_platform_focus.py::test_the_app_tabs_to_every_control
FAILED tests/gui/test_platform_focus.py::test_a_drop_down_with_tab_focus_only_is_reachable
FAILED tests/gui/test_mapping_connect_red.py::test_a_field_below_the_fold_can_take_a_drag
5 failed, 49 passed in 2.68s
```
