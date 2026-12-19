import os
from app import create_app

env = os.getenv("FLASK_ENV", "production")
app = create_app(env)
application = app

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)