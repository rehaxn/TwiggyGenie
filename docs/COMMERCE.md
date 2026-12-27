# Local commerce API

Start the server from the [README](../README.md). Use fake profile details during testing. This example creates one unique local account and adds a ₹343 dish from the supplied Bengaluru catalogue.

```powershell
$base = 'http://127.0.0.1:8000/api'
$account = @{
    email = "demo-$([guid]::NewGuid())@example.org"
    password = [guid]::NewGuid().ToString()
    profile = @{
        city = 'Bengaluru'
        address = 'Demo Road'
        diet = 'veg'
        allergens = @('peanut')
        budget = 500
    }
}
$session = Invoke-RestMethod "$base/signup" -Method Post -ContentType application/json -Body ($account | ConvertTo-Json)
$headers = @{Authorization = "Bearer $($session.token)"}
Invoke-RestMethod "$base/restaurants?veg=true&price=500" -Headers $headers
Invoke-RestMethod "$base/restaurants/R001/menu" -Headers $headers
Invoke-RestMethod "$base/cart/items" -Method Post -Headers $headers -ContentType application/json -Body '{"dish_id":"D0001","quantity":1}'
$preview = Invoke-RestMethod "$base/orders/preview" -Method Post -Headers $headers
$preview | Select-Object items,total,eta,approximate,requires_second_confirmation
```

Review the preview. Only run the next block if you want to place the simulated order.

```powershell
$body = @{confirmation_id = $preview.confirmation_id; confirmed = $true} | ConvertTo-Json
$order = Invoke-RestMethod "$base/orders" -Method Post -Headers $headers -ContentType application/json -Body $body
$order.status
if ($order.order_id) {
    Invoke-RestMethod "$base/orders/$($order.order_id)" -Headers $headers
}
```

For totals above ₹2,000 the first confirmation returns AWAITING_SECOND_CONFIRMATION. Ask again before making another POST with the newly returned confirmation_id. Only a response with an order_id represents a placed order.

## Routes

All paths below start with /api. Supply the bearer token except for signup and login.

| Method and path | Behaviour |
|---|---|
| POST /signup or /login | Signup takes the profile shown above. Login takes only email and password. Both return a 24-hour token. |
| GET or PATCH /profile | Read or partially update city, address, diet, allergens, budget or coordinates. Send lat and lng together. |
| GET /restaurants | Return open local restaurants and each best matching dish. |
| GET /restaurants/{id}/menu | Return eligible menu items. Closed and out-of-city restaurants have no eligible dishes. |
| GET or DELETE /cart | Read or clear the authenticated user's cart. |
| POST /cart/items | Add dish_id and optional quantity, incrementing any existing quantity. |
| PATCH or DELETE /cart/items/{dish_id} | Replace quantity or remove the line. |
| POST /orders/preview | Recheck the cart and issue a ten-minute confirmation. |
| POST /orders | Send confirmation_id and confirmed set to true. |
| GET /orders or /orders/{order_id} | List orders or track one order. |
| POST /orders/{order_id}/cancel | Cancel while PLACED or ACCEPTED. |

Search and menu filters include cuisine, veg, price, rating, eta, food, allergens, spice, diet and quantity. Price caps the total for the requested quantity. Rating is a restaurant minimum. ETA is in minutes. Repeat allergens to exclude several tags. A search filter applies to that search only. Store persistent restrictions in the profile before cart operations.

The server uses coordinates when supplied. It does not geocode address text. Otherwise it uses the city estimate. Food totals exclude fees. Check the catalogue's limitations before relying on allergen labels.
