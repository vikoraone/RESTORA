import logging
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger=logging.getLogger(__name__)


def publish_kitchen_ticket(outlet_id,payload):
    try:
        channel_layer=get_channel_layer()
        async_to_sync(channel_layer.group_send)(f'kitchen_{outlet_id.hex}',{'type':'kitchen.ticket','payload':payload})
    except Exception:
        # Tickets remain durable in PostgreSQL and are included in the next WebSocket snapshot.
        logger.exception('Could not publish kitchen ticket update; clients can reload the snapshot.')
