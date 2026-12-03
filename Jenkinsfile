pipeline {
    agent any
    parameters {
        string(name: 'DOCKERHUB_USER', defaultValue: '404meet', description: 'Docker Hub namespace')
        string(name: 'IMAGE_TAG', defaultValue: 'extra-v1', description: 'Unique image tag')
    }
    stages {
        stage('Build and push images') {
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub-creds', usernameVariable: 'DH_USER', passwordVariable: 'DH_TOKEN')]) {
                    sh '''
                        set -eu
                        echo "$DH_TOKEN" | docker login -u "$DH_USER" --password-stdin
                        trap 'docker logout' EXIT
                        for service in backend agent frontend; do
                            docker buildx build --platform linux/amd64 -f "$service/dockerfile" -t "$DOCKERHUB_USER/swe645-$service:$IMAGE_TAG" --push "$service"
                        done
                    '''
                }
            }
        }
    }
}
