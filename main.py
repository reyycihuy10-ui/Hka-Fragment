from flask import redirect
from hka_server import create_app

app = create_app()


@app.get('/')
def root():
    return redirect('/hka/')
