import os
from waitress import serve
from portal.web import create_app
if __name__=='__main__':
    serve(create_app(),host='127.0.0.1',port=int(os.getenv('EAT_PORTAL_PORT','8080')),
          threads=4,connection_limit=24,channel_timeout=30,max_request_body_size=2162688,
          clear_untrusted_proxy_headers=True)
