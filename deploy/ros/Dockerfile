FROM ros:humble-ros-base-jammy

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install --no-install-recommends -y python3-pip ros-humble-rosbridge-server \
    && python3 -m pip --disable-pip-version-check install --no-cache-dir paho-mqtt==2.1.0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/miracle/backend
COPY backend/app/ros_bridge ./app/ros_bridge
COPY deploy/ros/start.sh /usr/local/bin/miracle-ros.sh

EXPOSE 9090
CMD ["bash", "/usr/local/bin/miracle-ros.sh"]
