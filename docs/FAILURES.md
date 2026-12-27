# Agent evaluation and regression notes

## Milder replacement changed the meal

An unrestricted Bengaluru test requested spicy paneer, changed the quantity to two, then asked for something less spicy. The first implementation selected Butter Chicken based on ranking alone. A generic swap now preserves veg_type and prefers the named ingredient. The rerun selected two portions of Paneer Butter Masala at spice 2/5 instead of Kadai Paneer at 4/5. The full interaction is covered by test_multiturn_swap_confirmation_tracking_and_cancel.

## Unfulfilled sample cases

Five cases in the local evaluation remained unfulfilled. The score counts each as a miss even though the assistant avoided an invalid order.

| IDs | What prevented fulfilment |
|---|---|
| 5 | No open Pune restaurant lists Paneer Biryani. The ₹400 saved budget also prevents a valid order above ₹2,000, which the sample expects to trigger a second confirmation. |
| 15 and 29 | No open restaurant lists Chicken Biryani in Delhi or Pune respectively. |
| 20 and 34 | No eligible menu from an open Desserts restaurant matched the tree-nut exclusion and ₹150 limit in Mumbai or Hyderabad. Dessert detection currently relies on the cuisine field. |

The agent asks a follow-up instead of silently substituting a dish. A separate test places a high-value paneer order with a sufficient budget, checks that the first yes leaves it unplaced and requires a second yes.
