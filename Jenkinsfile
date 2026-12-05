pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    triggers {
        pollSCM('H/2 * * * *')
    }

    stages {
        stage('Checkout info') {
            steps {
                sh 'git log -1 --oneline'
            }
        }

        stage('Test') {
            steps {
                sh '''
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install --quiet -r requirements-dev.txt
                    pytest tests/ -q
                '''
            }
        }

        stage('Validate Compose') {
            steps {
                sh 'TAG=ci docker compose config --quiet'
            }
        }
    }
}
