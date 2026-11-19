import json
import logging
from typing import List, Dict, Any, Optional
from fastapi import WebSocket

logger = logging.getLogger(__name__)

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self.connection_brokers: Dict[WebSocket, Optional[int]] = {}

    async def connect(self, websocket: WebSocket, broker_id: Optional[int] = None):
        await websocket.accept()
        self.active_connections.append(websocket)
        self.connection_brokers[websocket] = broker_id
        logger.info(f"WebSocket client connected (Broker ID: {broker_id}). Total active: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        if websocket in self.connection_brokers:
            del self.connection_brokers[websocket]
        logger.info(f"WebSocket client disconnected. Total active: {len(self.active_connections)}")

    async def broadcast(self, event_type: str, data: Any, broker_id: Optional[int] = None):
        message = json.dumps({"type": event_type, "data": data}, default=str)
        disconnected = []
        for connection in self.active_connections:
            conn_broker = self.connection_brokers.get(connection)
            # If target broker_id is specified, only send to clients with matching broker_id or global (None)
            if broker_id is not None and conn_broker is not None and conn_broker != broker_id:
                continue

            try:
                await connection.send_text(message)
            except Exception as e:
                logger.warning(f"Error sending WebSocket message to client: {e}")
                disconnected.append(connection)

        for dead in disconnected:
            self.disconnect(dead)

manager = ConnectionManager()
