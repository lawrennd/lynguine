"""Google Sheets readers and writers (CIP-0030).

Public names are re-exported from ``lynguine.access.io``.
"""
from __future__ import annotations








def _facade():
    """Return the public io facade so monkeypatches on that module apply."""
    from lynguine.access import io as _io
    return _io

def _require_gspread():
    """
    Raise an explicit ImportError when Google Sheets support is not installed.

    :raises ImportError: If ``gspread_pandas`` could not be imported.
    """
    if not _facade().GSPREAD_AVAILABLE:
        raise ImportError(_facade().GSHEETS_EXTRA_MESSAGE)

def extract_sheet(details, gsheet=True):
    """
    Extract the sheet name from details

    :param details: The details of the file to be read.
    :type details: dict
    :param gsheet: Whether to use gspread_pandas.
    :type gsheet: bool
    """
    if 'sheet' in details:
        return details['sheet']
    elif gsheet:
        return 0
    else:
        return None

def _get_google_sheets_config(details):
    """
    Get Google Sheets configuration using secure credential management.
    
    This function retrieves Google Sheets credentials securely, falling back
    to the legacy context-based approach if secure credentials are not available.
    A request that is refused, or over the rate limit, does not fall back.
    
    :param details: The details dictionary that may contain credential references
    :type details: dict
    :return: Configuration dictionary for gspread_pandas
    :rtype: dict
    :raises AccessDeniedError: If access to the credential is refused
    :raises RateLimitError: If there are too many requests for the credential
    :raises ValueError: If credentials cannot be retrieved
    """
    gconfig = {}
    # Try secure credential management first
    if _facade().SECURE_CREDENTIALS_AVAILABLE:
        try:
            # Get access controller for authorization
            access_controller = _facade().get_access_controller()
            # Determine which credential to use
            credential_key = None
            if 'credential' in details:
                # Explicit credential reference in details
                credential_key = details['credential']
            elif 'google_oauth' in _facade().ctxt:
                # Check if context has a credential reference
                oauth_config = _facade().ctxt['google_oauth']
                if isinstance(oauth_config, str) and oauth_config.startswith('${credential:'):
                    # Extract credential key from reference
                    credential_key = oauth_config[13:-1]  # Remove ${credential: and }
            else:
                # Default credential keys
                credential_key = 'google_sheets_oauth'
            if credential_key:
                # Authorize access
                try:
                    access_controller.authorize_access(credential_key=credential_key, operation=_facade().AccessLevel.READ, context='google_sheets_read')
                except (_facade().AccessDeniedError, _facade().RateLimitError):
                    _facade().log.error(f'Access denied for Google Sheets credential {_facade().redact_credential_identifier(credential_key)}')
                    raise
                # Get credential from manager
                credential_manager = _facade().get_credential_manager()
                try:
                    credential = credential_manager.get_credential(credential_key, credential_type='google_oauth')
                    if credential and 'value' in credential:
                        cred_value = credential['value']
                        if isinstance(cred_value, dict):
                            # Expand environment variables in credential values
                            for key, val in cred_value.items():
                                if isinstance(val, str):
                                    gconfig[key] = _facade().os.path.expandvars(val)
                                else:
                                    gconfig[key] = val
                            _facade().log.debug('Using secure credential management for Google Sheets')
                            return gconfig
                except _facade().CredentialNotFoundError:
                    safe_credential_key = _facade().redact_credential_identifier(credential_key)
                    _facade().log.warning(f"Credential '{safe_credential_key}' not found in secure storage, falling back to context-based credentials")
                except _facade().CredentialValidationError as e:
                    _facade().log.warning(f'Credential validation failed: {e}, falling back to context-based credentials')
        except (_facade().AccessDeniedError, _facade().RateLimitError):
            # A refusal must not fall back to other credentials.
            raise
        except Exception as e:
            _facade().log.warning(f'Error using secure credential management: {e}, falling back to context-based credentials')
    # Fallback to legacy context-based approach
    if 'google_oauth' in _facade().ctxt:
        _facade().log.debug('Using legacy context-based credentials for Google Sheets')
        for key, val in _facade().ctxt['google_oauth'].items():
            if isinstance(val, str):
                gconfig[key] = _facade().os.path.expandvars(val)
            else:
                gconfig[key] = val
        return gconfig
    elif 'gspread_pandas' in _facade().ctxt:
        _facade().log.debug('Using legacy gspread_pandas context-based credentials')
        for key, val in _facade().ctxt['gspread_pandas'].items():
            if isinstance(val, str):
                gconfig[key] = _facade().os.path.expandvars(val)
            else:
                gconfig[key] = val
        return gconfig
    else:
        errmsg = "No Google Sheets credentials found. Configure credentials using secure credential management or add 'google_oauth' to your context configuration."
        _facade().log.error(errmsg)
        raise ValueError(errmsg)

def _apply_sheet_dtypes(data, details):
    """
    Give the columns named in ``dtypes`` their declared types.

    Google Sheets gives every cell as text. In a declared column a blank cell is
    missing, and ``TRUE`` and ``FALSE`` are booleans. Other columns are unchanged.

    :param data: The data read from the sheet.
    :type data: pandas.DataFrame
    :param details: The details of the sheet to be read.
    :type details: dict
    :return: The data with declared types applied.
    :rtype: pandas.DataFrame
    :raises DeclaredTypeError: If a cell does not match its declared type
    """
    from ..util.dtypes import apply_declared_dtypes, parse_dtypes_declaration

    source = details.get('filename')
    declared = parse_dtypes_declaration(details.get('dtypes'), source=source)
    data = data.copy()
    for column, logical in declared.items():
        if column in data.columns:
            cells = {'': None, 'TRUE': True, 'FALSE': False} if logical == 'bool' else {'': None}
            values = [cells.get(cell, cell) if isinstance(cell, str) else cell for cell in data[column]]
            data[column] = _facade().pd.Series(values, index=data.index, dtype=object)
    return apply_declared_dtypes(data, declared, source=source)

def read_gsheet(details):
    """
    Read data from a Google sheet using secure credential management.

    Columns named in ``dtypes`` are given their declared types. Other columns are text.

    :param details: The details of the file to be read.
    :type details: dict
    :return: The data read from the file.
    :rtype: pandas.DataFrame
    :raises DeclaredTypeError: If a cell does not match its declared type
    :raises ValueError: If credentials cannot be retrieved
    :raises ImportError: If the ``gsheets`` extra is not installed
    """
    _facade()._require_gspread()
    filename = _facade().extract_full_filename(details)
    _facade().log.debug(f'Reading Google sheet named {filename}')
    sheet = _facade().extract_sheet(details)
    # Use secure credential management
    gconfig = _facade()._get_google_sheets_config(details)
    gsheet = _facade().gspd.Spread(spread=filename, sheet=sheet, config=gconfig)
    data = gsheet.sheet_to_df(index=None, header_rows=details['header'] + 1, start_row=details['header'] + 1)
    return _apply_sheet_dtypes(_facade()._store_frame(data), details)

def write_gsheet(df, details):
    """
    Write data to a Google sheet using secure credential management.

    :param df: The data to be written.
    :type df: pandas.DataFrame or lynguine.data.CustomDataFrame
    :param details: The details of the file to be written.
    :type details: dict
    :raises ValueError: If credentials cannot be retrieved
    :raises ImportError: If the ``gsheets`` extra is not installed
    """
    _facade()._require_gspread()
    filename = _facade().extract_full_filename(details)
    sheet = _facade().extract_sheet(details)
    _facade().log.debug(f'Writing Google sheet named {filename}')
    # Use secure credential management
    gconfig = _facade()._get_google_sheets_config(details)
    gsheet = _facade().gspd.Spread(spread=filename, sheet=sheet, create_spread=True, config=gconfig)
    # Missing cells are written as empty text, which typed columns cannot hold.
    df = _facade()._as_pandas(df)
    if df.isna().any(axis=None):
        df = df.astype(object)
    gsheet.df_to_sheet(df=df, index=False, headers=True, replace=True, sheet=sheet, start=(details['header'] + 1, 1))

