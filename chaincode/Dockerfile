# The contract running as its own service, which the peers call.
# Built from chaincode/build/image, which package.sh fills in, so that this build
# downloads no packages.
FROM hyperledger/fabric-nodeenv:2.5
WORKDIR /opt/chaincode
COPY . .
# The base image runs as root; the contract needs no rights at all.
USER node
# The address and package ID are given when the container starts.
CMD ["sh", "-c", "exec node_modules/.bin/fabric-chaincode-node server --chaincode-address=\"$CHAINCODE_SERVER_ADDRESS\" --chaincode-id=\"$CHAINCODE_ID\""]
