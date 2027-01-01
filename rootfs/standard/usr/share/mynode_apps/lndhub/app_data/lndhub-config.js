let config = {
    enableUpdateDescribeGraph: false,
    postRateLimit: 100,
    rateLimit: 200,
    forwardReserveFee: 0.01, // default 0.01
    intraHubFee: 0.003, // default 0.003
    //bitcoind: {
    //  rpc: 'http://mynode:bolt@127.0.0.1:8332/wallet/wallet.dat',
    //},
    redis: {
      port: 6379,
      host: 'db',
      family: 4,
      password: 'MYNODE_REDIS_PASSWORD', // filled in by pre_lndhub.sh
      db: 0,
    },
    lnd: {
      url: 'host.docker.internal:10009',
      password: '',
    },
  };
  
  if (process.env.CONFIG) {
    console.log('using config from env');
    config = JSON.parse(process.env.CONFIG);
  }
  
  module.exports = config;