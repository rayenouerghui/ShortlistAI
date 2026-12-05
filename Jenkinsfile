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

    environment {
        IMAGE = 'ghcr.io/rayenouerghui/shortlistai'
        TRIVY = 'aquasec/trivy:0.69.3'
        APP_HOST = '172.31.39.58'
    }

    stages {
        stage('Checkout info') {
            steps {
                script {
                    env.TAG = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim()
                }
                sh 'git log -1 --oneline'
                echo "Image tag for this build: ${env.TAG}"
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

        stage('Build image') {
            steps {
                sh 'docker build -t ${IMAGE}:${TAG} .'
            }
        }

        stage('Trivy report') {
            steps {
                sh '''
                    docker run --rm \
                      -v /var/run/docker.sock:/var/run/docker.sock \
                      -v trivy-cache:/root/.cache/ \
                      ${TRIVY} image --severity HIGH,CRITICAL --ignore-unfixed \
                      --no-progress --exit-code 0 ${IMAGE}:${TAG}
                '''
            }
        }

        stage('Trivy gate') {
            steps {
                sh '''
                    docker run --rm \
                      -v /var/run/docker.sock:/var/run/docker.sock \
                      -v trivy-cache:/root/.cache/ \
                      ${TRIVY} image --severity CRITICAL --ignore-unfixed \
                      --no-progress --exit-code 1 ${IMAGE}:${TAG}
                '''
            }
        }

        stage('Push image') {
            steps {
                withCredentials([usernamePassword(credentialsId: 'ghcr-creds',
                                                  usernameVariable: 'GH_USER',
                                                  passwordVariable: 'GH_TOKEN')]) {
                    sh '''
                        echo "$GH_TOKEN" | docker login ghcr.io -u "$GH_USER" --password-stdin
                        docker push ${IMAGE}:${TAG}
                        docker logout ghcr.io
                    '''
                }
            }
        }

        stage('Deploy') {
            steps {
                withCredentials([sshUserPrivateKey(credentialsId: 'app-deploy-key',
                                                   keyFileVariable: 'KEY',
                                                   usernameVariable: 'DEPLOY_USER')]) {
                    sh '''
                        OPTS="-i $KEY -o StrictHostKeyChecking=accept-new -o BatchMode=yes"
                        REMOTE="${DEPLOY_USER}@${APP_HOST}"
                        scp $OPTS docker-compose.yml $REMOTE:/opt/shortlistai/docker-compose.yml
                        scp $OPTS nginx/nginx.conf $REMOTE:/opt/shortlistai/nginx/nginx.conf
                        scp $OPTS scripts/deploy.sh $REMOTE:/opt/shortlistai/deploy.sh
                        ssh $OPTS $REMOTE "chmod +x /opt/shortlistai/deploy.sh && /opt/shortlistai/deploy.sh ${TAG}"
                    '''
                }
            }
        }
    }
}
