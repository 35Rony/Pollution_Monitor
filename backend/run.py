from app import app
import os
from dotenv import load_dotenv

load_dotenv()

if __name__ == '__main__':
    app.run(
        host=os.getenv('API_HOST', '0.0.0.0'),
        port=int(os.getenv('API_PORT', 5000)),
        debug=os.getenv('FLASK_DEBUG', 'True') == 'True'
    )