# Containerized Flask Service

**Mikhail Shishmakov · MIPT · DevOps coursework · Assignment 2, variants 1 and 2**

This small Flask application demonstrates Docker port publishing and runtime configuration. It serves a page at `/` and returns a JSON health response at `/health`. You can change the application name and port without rebuilding the image.

[Application code](app.py) · [Dockerfile](Dockerfile) · [Python dependencies](requirements.txt)

## Run locally

With Docker running, build the image and start the container.

~~~bash
git clone https://github.com/mikhailshish/mikhailshish.git
cd mikhailshish/bioinformatics-engineering/devops/docker-flask
docker build -t flask-health .
docker run -d --rm --name flask-demo -p 127.0.0.1:8080:8080 flask-health
~~~

Open [the home page](http://127.0.0.1:8080/) or check the health endpoint from a terminal.

~~~bash
curl -i http://127.0.0.1:8080/health
~~~

The expected response is HTTP 200 with this JSON body.

~~~json
{"app":"Docker Homework App","status":"ok"}
~~~

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_NAME` | `Docker Homework App` | Sets the name shown on the page and in the health response. |
| `PORT` | `8080` | Sets the listening port inside the container. |
| `DEBUG` | `false` | Controls Flask debug mode for local development. |

Flask listens on `0.0.0.0` inside the container. Docker publishes that port on the host’s loopback interface. In the example below, the browser connects to port 8081 and Docker forwards the request to port 9000 in the container.

~~~bash
docker run -d --rm --name flask-custom -p 127.0.0.1:8081:9000 -e PORT=9000 -e APP_NAME=Demo flask-health
curl --retry 5 --retry-connrefused http://127.0.0.1:8081/health
~~~

Once the second container starts, its health endpoint reports `Demo` as the application name.

## Logs and cleanup

~~~bash
docker logs flask-demo
docker stop flask-demo
~~~

If you started the second container, run `docker stop flask-custom` as well. Both containers use `--rm` for automatic removal on exit.

**Related project** · [Flask with Docker Compose, Nginx, PostgreSQL and Redis](../docker-compose/)
