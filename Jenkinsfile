pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        timeout(time: 20, unit: 'MINUTES')
    }

    environment {
        COUNTRY_DIR = 'backend\\backend-country'
        CENTRAL_DIR = 'backend\\backend-central'

        PYTHON = 'C:\\Users\\mbare\\AppData\\Local\\Programs\\Python\\Python312\\python.exe'
    }

    stages {

        stage('Checkout') {
            steps {
                checkout scm
                bat 'git log -1 --oneline || ver>nul'
            }
        }

        stage('Setup Python') {
            steps {
                dir("${COUNTRY_DIR}") {
                    bat '''
                        "%PYTHON%" -m venv .venv
                        call .venv\\Scripts\\activate.bat
                        python -m pip install --upgrade pip
                        pip install -r requirements.txt -r requirements-dev.txt
                    '''
                }
                dir("${CENTRAL_DIR}") {
                    bat '''
                        "%PYTHON%" -m venv .venv
                        call .venv\\Scripts\\activate.bat
                        python -m pip install --upgrade pip
                        pip install -r requirements.txt -r requirements-dev.txt
                    '''
                }
            }
        }

        stage('Test') {
            steps {
                dir("${COUNTRY_DIR}") {
                    bat '''
                        call .venv\\Scripts\\activate.bat
                        pytest
                    '''
                }
                // Central : authentification, rôles et permissions.
                dir("${CENTRAL_DIR}") {
                    bat '''
                        call .venv\\Scripts\\activate.bat
                        pytest
                    '''
                }
            }
        }

        stage('Qualité') {
            steps {
                dir("${COUNTRY_DIR}") {
                    bat '''
                        call .venv\\Scripts\\activate.bat
                        ruff check .
                    '''
                }
                dir("${CENTRAL_DIR}") {
                    bat '''
                        call .venv\\Scripts\\activate.bat
                        ruff check .
                    '''
                }
            }
        }
    }

    post {
        always {
            junit testResults: "${COUNTRY_DIR}\\reports\\junit.xml, ${CENTRAL_DIR}\\reports\\junit.xml", allowEmptyResults: true
            archiveArtifacts artifacts: "${COUNTRY_DIR}\\reports\\*.xml, ${CENTRAL_DIR}\\reports\\*.xml", allowEmptyArchive: true
        }
        success {
            echo '✅ Pipeline réussie : tests et qualité OK.'
        }
        failure {
            echo '❌ Pipeline en échec : consultez le stage fautif et le rapport de tests.'
        }
    }
}