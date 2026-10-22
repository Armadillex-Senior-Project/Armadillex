# ﻿Armadillex
# Requirements
- Python 3.14+ — [python.org](https://www.python.org/)
- Flask — [Flask Installation Guide](https://flask.palletsprojects.com/en/stable/installation/)

## Installation for Development
### 1. Create a folder and navigate to it, open command prompt in it

### 2. Clone the repo
- ```git clone https://github.com/Armadillex-Senior-Project/Armadillex```

### 3. Flask
- Create virtual environment
    - ```py -3 -m venv .venv```
- Activate the environment
    - ```.venv\Scripts\activate```
- Install Flask
    - ```pip install Flask```

### 4. Database
- Initialize database
    - ```flask --app armadillex init-db```

### 5. Logstash
- Install Logstash
## Running the App
### 1. Start Flask and run it locally
- ```flask --app armadillex run --debug```
- Open http://127.0.0.1:5000/
