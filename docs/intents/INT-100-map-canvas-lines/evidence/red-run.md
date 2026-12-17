# INT-100 red run

The tests ran before the change (Dec 17): 4 of 6 failed. The field list was alphabetical (AccountNumber first, not Name), and the lane had no way to fade arrows. The 2 that passed were the cases that should not change: no links keeps the order, and a search filters the list.

```text
E       AssertionError: assert ['AccountNumb...e', 'Website'] == ['Name', 'Pho...n', 'Website']
E         
E         At index 0 diff: 'AccountNumber' != 'Name'
E         Use -v to get more diff
E       AttributeError: 'LinkLane' object has no attribute 'faded'
E       AttributeError: 'LinkLane' object has no attribute 'faded'
E       AttributeError: 'LinkLane' object has no attribute 'faded'
FAILED tests/gui/test_map_canvas_order.py::test_linked_fields_come_first_in_the_order_of_their_columns
FAILED tests/gui/test_map_canvas_order.py::test_nothing_picked_shows_every_arrow_at_full_strength
FAILED tests/gui/test_map_canvas_order.py::test_picking_a_link_fades_the_others
FAILED tests/gui/test_map_canvas_order.py::test_picking_a_column_fades_the_arrows_of_other_columns
4 failed, 2 passed in 0.43s
```
