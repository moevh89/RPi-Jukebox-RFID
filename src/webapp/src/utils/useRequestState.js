import { useCallback, useState } from 'react';

import request from './request';

/**
 * State of a backend object that is read and changed with requests.
 * `run(command, kwargs)` sends the request and stores its result as `status`, or the error as `error`.
 */
const useRequestState = () => {
  const [status, setStatus] = useState(undefined);
  const [error, setError] = useState(undefined);

  const run = useCallback(async (command, kwargs) => {
    const { result, error } = await (kwargs === undefined ? request(command) : request(command, kwargs));
    if (error) {
      setError(String(error));
      return;
    }
    setError(undefined);
    setStatus(result);
  }, []);

  return { status, error, setError, run };
};

export default useRequestState;
