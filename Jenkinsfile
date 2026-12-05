pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
    }

    parameters {
        booleanParam(
            name: 'FORCE_TEST_FAILURE',
            defaultValue: false,
            description: 'Set only to verify failure reporting, cleanup, and publish gating.'
        )
    }

    stages {
        stage('Build') {
            steps {
                script {
                    def jobSlug = env.JOB_NAME.toLowerCase()
                    jobSlug = jobSlug.replaceAll(/[^a-z0-9]+/, '-').replaceAll(/^-+|-+$/, '').take(24)
                    def commit = sh(
                        script: 'git rev-parse --short=8 HEAD',
                        returnStdout: true
                    ).trim()
                    def testDatabasePassword = UUID.randomUUID().toString().replace('-', '')
                    env.COMPOSE_PROJECT_NAME =
                        "wog-${jobSlug}-${env.BUILD_NUMBER}-${UUID.randomUUID().toString().take(8)}"
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${commit}"
                    env.GAMES_HOST_PORT = '8778'
                    env.SCORES_HOST_PORT = '8777'
                    env.MYSQL_ROOT_PASSWORD = testDatabasePassword
                    env.MYSQL_PASSWORD = testDatabasePassword
                    env.DOCKERHUB_NAMESPACE = 'arikd12'
                    env.GAMES_TEST_IMAGE = "wog-${jobSlug}-games-test:${env.IMAGE_TAG}"
                    env.SCORES_TEST_IMAGE = "wog-${jobSlug}-scores-test:${env.IMAGE_TAG}"
                }

                script {
                    env.GAMES_IMAGE = "docker.io/${env.DOCKERHUB_NAMESPACE}/world-of-games-games:${env.IMAGE_TAG}"
                    env.SCORES_IMAGE = "docker.io/${env.DOCKERHUB_NAMESPACE}/world-of-games-scores:${env.IMAGE_TAG}"
                }
                sh 'docker compose -f docker-compose.yml build games scores'
                sh 'docker compose -f docker-compose.yml -f docker-compose.test.yml build games scores'
            }
        }

        stage('Run') {
            steps {
                sh '''
                    docker compose -f docker-compose.yml -f docker-compose.test.yml \
                        up --detach --no-build --wait --wait-timeout 180 \
                        games scores selenium
                    docker compose -f docker-compose.yml -f docker-compose.test.yml ps
                '''
            }
        }

        stage('Test') {
            steps {
                script {
                    def applicationUrl = params.FORCE_TEST_FAILURE
                        ? 'http://intentional-test-failure.invalid:5000'
                        : 'http://games:5000'
                    withEnv(["APPLICATION_URL=${applicationUrl}"]) {
                        sh '''
                            docker compose -f docker-compose.yml -f docker-compose.test.yml \
                                exec -T \
                                -e APPLICATION_URL="$APPLICATION_URL" \
                                -e SCORE_SERVICE_URL=http://scores:5000 \
                                -e SELENIUM_REMOTE_URL=http://selenium:4444/wd/hub \
                                games python /service/tests/e2e.py
                        '''
                    }
                }
            }
        }

        stage('Publish') {
            when {
                expression { currentBuild.currentResult == 'SUCCESS' }
            }
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'dockerhub-credentials',
                        usernameVariable: 'DOCKERHUB_USERNAME',
                        passwordVariable: 'DOCKERHUB_TOKEN'
                    )
                ]) {
                    sh '''
                        set +x
                        printf '%s' "$DOCKERHUB_TOKEN" |
                            docker login --username "$DOCKERHUB_USERNAME" --password-stdin
                        trap 'docker logout >/dev/null 2>&1 || true' EXIT
                        docker push "$GAMES_IMAGE"
                        docker push "$SCORES_IMAGE"
                    '''
                }
            }
        }

    }

    post {
        always {
            script {
                if (env.COMPOSE_PROJECT_NAME) {
                    if (currentBuild.currentResult != 'SUCCESS') {
                        def logStatus = sh(
                            returnStatus: true,
                            script: 'docker compose -f docker-compose.yml -f docker-compose.test.yml logs --no-color'
                        )
                        if (logStatus != 0) {
                            echo "Could not collect test environment logs (exit code ${logStatus})."
                        }
                    }
                    sh 'docker compose -f docker-compose.yml -f docker-compose.test.yml down --volumes --remove-orphans'
                } else {
                    echo 'No test Compose project was created.'
                }
            }
        }
    }
}
