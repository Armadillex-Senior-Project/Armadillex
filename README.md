# Armadillex
## Download Requirements
- Git — [git-scm.com](https://git-scm.com/)
- Python 3.14+ — [python.org](https://www.python.org/)
- Logstash — [Logstash Installation Guide](https://www.elastic.co/downloads/logstash)
- Elasticsearch — [Elasticsearch Installation Guide](https://www.elastic.co/downloads/elasticsearch)

## Installation for Development
### 1. Create a folder and navigate to it, open command prompt in it

### 2. Clone the repo
- ```git clone https://github.com/Armadillex-Senior-Project/Armadillex```
- ```cd Armadillex```

### 3. Flask and its Packages
- Create virtual environment
    - ```py -3 -m venv .venv```
- Activate the environment
    - ```.venv\Scripts\activate```
- Install the Requirements
    - ```pip install -r requirements.txt```

### 4. Database
- Initialize database
    - ```flask --app armadillex init-db```

### 5. Elasticsearch
- Download, then unzip and install Elasticsearch
    - Open a command prompt in its folder, and run ```bin\elasticsearch.bat``` once.
    - Copy the ```elastic``` password it prints. When you have saved the password, stop it with Ctrl+C
    - This also creates the certificate
    - Note the file path for ENVs later
        - EX: ```C:\Users\Username\ELK\Elasticsearch\elasticsearch-9.5.5```

### 6. Logstash
- Download, then unzip and install Logstash
    - Copy ```http_ca.crt``` from Elasticsearch's ```config\certs\``` folder into Logstash's ```config\certs\``` folder (create ```certs``` if it's missing).
    - Note the file path for ENVs later
        - EX: ```C:\Users\Username\ELK\Logstash\logstash-9.5.5```

### 7. Set ENVs
- Press the Windows key and type ```environment variables```. Pick "Edit environment variables for your account".
- In the top box, User variables, click New
- Fill in the Variable name (EX: ```LS_HOME```) and the Variable value (EX: ```C:\Users\Username\ELK\Logstash\logstash-9.5.5```), then click OK.
- Repeat for each variable, then click OK on the main window to save. Name them as written below.
- Armadillex Path
    - ARMADILLEX ```C:\Users\Username\Armadillex```
- Logstash Path
    - LS_HOME ```C:\Users\Username\ELK\Logstash\logstash-9.5.5```
- Elasticsearch Path
    - ES_HOME ```C:\Users\Username\ELK\Elasticsearch\elasticsearch-9.5.5```
- Elasticsearch Password
    - ES_PASSWORD ```your-elastic-password```
- Open a new command prompt afterward (and restart VS Code if you use its terminal) so it picks up the variables

## Running the App
### 1. Start Elasticsearch
- ```"%ES_HOME%\bin\elasticsearch.bat"```

### 2. Start Logstash
- ```"%LS_HOME%\bin\logstash.bat" -f "%ARMADILLEX%\logstash\armadillex.conf"```

### 3. Start Flask and run it locally
- In the Armadillex folder, with the venv activated
    - ```flask --app armadillex run --debug```
    - Open http://127.0.0.1:5000/
