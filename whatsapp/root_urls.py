from django.urls import path
from whatsapp import broker_tools_views as bt

urlpatterns = [
    path('chat', bt.chat_redirect),
    path('chat/', bt.chat_redirect),
    path('broker-tools/', bt.broker_tools_view, name='broker_tools'),
    path('broker-tools/api/flow-config/', bt.broker_tools_save_config, name='broker_tools_save_config'),
    path('broker-tools/api/rates/', bt.broker_tools_rates_api, name='broker_tools_rates_api'),
    path('broker-tools/api/rates/bulk/', bt.broker_tools_save_rates_bulk, name='broker_tools_save_rates_bulk'),
    path('broker-tools/api/rates/<int:rate_id>/update/', bt.broker_tools_update_rate, name='broker_tools_update_rate'),
    path('broker-tools/api/rates/<int:rate_id>/delete/', bt.broker_tools_delete_rate, name='broker_tools_delete_rate'),
    path('broker-tools/api/ipo-toggle/', bt.broker_tools_toggle_ipo, name='broker_tools_toggle_ipo'),
    path('broker-tools/api/groups/', bt.broker_tools_groups_api, name='broker_tools_groups_api'),
    path('check-broker-session/', bt.check_broker_session, name='check_broker_session'),
]
