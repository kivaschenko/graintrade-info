# TODO LIST

Merge chat into the backend as a `/chat` router while keeping its existing `messages` table for the first release.

1. Move chat code into backend:
   - `backend/app/routers/chat.py`: HTTP history/delete routes and WebSocket route.
   - `backend/app/models/messages_model.py`: asyncpg queries replacing chat-room’s synchronous SQLAlchemy CRUD.
   - `backend/app/service_layer/chat_service.py`: persist, broadcast, publish `message.events`.
   - Register the router in `main.py`.

2. Reuse backend infrastructure:
   - Use `database.py`’s `asyncpg` pool; do not retain the chat service’s blocking SQLAlchemy session.
   - Reuse `rabbit_mq.py`, which already defines `QueueName.MESSAGE_EVENTS`.
   - Keep the existing `messages` schema initially, since backend already queries `public.messages` in `items_model.py`.

3. Fix authentication as part of the move:
   - Derive sender identity from the backend JWT, never from WebSocket JSON.
   - Require `Authorization: Bearer ...` for history/delete routes.
   - Authenticate the WebSocket before accepting it, using a short-lived WebSocket token or a JWT passed through `Sec-WebSocket-Protocol`. Avoid putting a long-lived JWT in the URL.
   - Verify that the recipient exists and that the item exists before storing a message.
   - Keep username-shaped API responses temporarily for frontend compatibility, while internally resolving the authenticated `user_id` to its username.

4. Cut over the frontend and infrastructure:
   - Update `ItemChat.vue` to use the backend origin for history and WebSocket requests, and stop sending `sender_id` / `current_user`.
   - Remove `VUE_APP_CHAT_HTTP_URL` and `VUE_APP_CHAT_WS_URL` once all environments use the backend URL.
   - Remove the `chat-room` service and frontend dependency from `docker-compose.yaml`.
   - Retire or redirect `chat.graintrade.info.conf` to `api.graintrade.info`; the new routes should be served through the backend proxy.

Recommended rollout: deploy backend with both the legacy chat domain proxying to backend and the new API origin, update frontend, verify message delivery/history/notifications, then remove the container and old DNS/proxy config. This avoids a client-visible outage.

The current chat implementation is particularly worth changing during the merge: it lets callers impersonate any `sender_id`, and its HTTP routes accept `current_user` as an untrusted query parameter.

Created 5 todos