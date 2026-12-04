# Armadillex
Armadillex is a cybersecurity threat detection dashboard. It ingests uploaded server logs, uses machine learning (an Isolation Forest model) to detect anomalous activity, and displays alerts and trends in Kibana dashboards. Built as a senior project using Python, Flask, Elasticsearch, Logstash, Kibana, scikit-learn, and SQLite.

<img width="100%" alt="Armadillex analyst dashboard showing anomaly alerts" src="https://github.com/user-attachments/assets/94ec0616-ff90-48c2-bea1-f8cda576f5b4" />

*Analyst view: detected anomalies and alerts by severity.*

## Download Requirements
- Git — [git-scm.com](https://git-scm.com/)
- Python 3.14+ — [python.org](https://www.python.org/)
- Logstash 9.5.5 — [Logstash Installation Guide](https://www.elastic.co/downloads/logstash)
- Elasticsearch 9.5.5 — [Elasticsearch Installation Guide](https://www.elastic.co/downloads/elasticsearch)
- Kibana 9.5.5 — [Kibana Installation Guide](https://www.elastic.co/downloads/kibana)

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
- Kibana Path
    - KB_HOME ```C:\Users\Username\ELK\Kibana\kibana-9.5.5```
- Open a new command prompt afterward (and restart VS Code if you use its terminal) so it picks up the variables

### 8. Kibana
- Ensure Elasticsearch is running first
- Run the batch file next
    - ```%KB_HOME%\bin\kibana.bat```
- You'll then get the following message
    - ```Kibana has not been configured. Go to http://localhost:5601/?code=XXXXXX to get started.```
    - Note: XXXXXX is replaced with your 6-digit code
- Click on the link provided and it will open a browser to configure Elastic.
- In a new terminal, reset the enrollment token for Elasticsearch (expires after 30 minutes): 
    - ```%ES_HOME%\bin\elasticsearch-create-enrollment-token.bat --scope kibana``` Note: if it fails, try: ```%ES_HOME%\bin\elasticsearch-create-enrollment-token.bat -s kibana -f```
- Copy the generated token and paste it in the "Enrollment token" part of the browser.
- On the browser, it should display:
    ```
    Saving settings
    Starting Elastic
    Completing setup
    ```
- It will eventually loop and keep retrying, so do the yml config below to fix it
    - In a CMD terminal that's not running Elasticsearch or Kibana, generate the encryption keys necessary ```%KB_HOME%\bin\kibana-encryption-keys.bat generate```. The end of the terminal will show:
        ```
        Settings:
        xpack.encryptedSavedObjects.encryptionKey: <encryption-key>
        xpack.reporting.encryptionKey: <reporting-encryption-key>
        xpack.security.encryptionKey: <security-encryption-key>
        ```
    - Note: Keep terminal open.
    - In a text editor such as Notepad++, change the IPs to localhost and copy the generated encryption keys to the end of the kibana.yml file and save afterwards:
        - Note: Only change the IPs and add the encryption keys
        ```
        # This section was automatically generated during setup.
        elasticsearch.hosts: [https://localhost:9200]
        elasticsearch.serviceAccountToken: <TOKEN>
        elasticsearch.ssl.certificateAuthorities: [C:\ELK\kibana-9.5.5\data\ca_1793143056992.crt]
        xpack.fleet.outputs: [{id: fleet-default-output, name: default, is_default: true, is_default_monitoring: true, type: elasticsearch, hosts: [https://localhost:9200], ca_trusted_fingerprint: <fingerprint>}]

        xpack.encryptedSavedObjects.encryptionKey: <encryption-key>
        xpack.reporting.encryptionKey: <reporting-encryption-key>
        xpack.security.encryptionKey: <security-encryption-key>
        ```
- Restart Kibana.
    - Go to the Kibana running terminal and stop it with ```Ctrl + C```. If it asks, press ```y``` to confirm.
    - Start Kibana again: ```%KB_HOME%\bin\kibana.bat```
    - Verify Kibana starts successfully and log in if prompted.
        - username: ```elastic```
        - password: ```<your_ES_pass>```
- Import the Kibana dashboards
    - The dashboards are saved in ```kibana\armadillex-dashboards.ndjson```
    - Make sure Elasticsearch and Kibana are running, then open Kibana at ```http://localhost:5601```
    - Open the menu and go to ```Stack Management -> Saved Objects```
    - Click ```Import``` and choose the dashboard file
    - Keep the default options and click ```Import```
    - You should now see the General and Analyst Views under ```Dashboards```
        - Note: They will have no data if it is the first time on startup, an empty state is expected

## Running the App
### 1. Start Elasticsearch
- ```"%ES_HOME%\bin\elasticsearch.bat"```

### 2. Start Logstash
- ```"%LS_HOME%\bin\logstash.bat" -f "%ARMADILLEX%\logstash\armadillex.conf"```

### 3. Start Kibana
- ```"%KB_HOME%\bin\kibana.bat"```

### 4. Start Flask and run it locally
- In the Armadillex folder, with the venv activated
    - ```flask --app armadillex run --debug```
    - Open http://127.0.0.1:5000/
