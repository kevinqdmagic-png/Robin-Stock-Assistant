"""Source contracts for SSE STAR disclosures: CNY 10,000 and nested categories."""
from datetime import date
from decimal import Decimal
from collections import Counter
import re
from urllib.parse import urlencode


def main_category_url(day, code, ref_type):
    """SSE main-board classifications are absent from the ordinary text file."""
    day = date.fromisoformat(day).strftime('%Y%m%d')
    if not re.fullmatch(r'60\d{4}', str(code)) or ref_type not in {'Z3', 'Z4', 'Z5', 'Z6', 'Z7', 'Z8'}:
        raise ValueError('invalid_main_classification_request')
    return 'https://query.sse.com.cn/marketdata/tradedata/queryTradeOpenInfo.do?' + urlencode({
        'tradeDate': day, 'secCode': code, 'refType': ref_type,
        'Token': 'QUERY', 'orderB': 'desc', 'orderS': 'desc'})


def parse_main_categories(payload, day, code):
    """Preserve nested investor categories; never manufacture seat net flows."""
    expected = date.fromisoformat(day).strftime('%Y%m%d')
    page = payload.get('pageHelp') or {}
    rows = page.get('data')
    if not isinstance(rows, list) or not rows:
        raise ValueError('missing_main_classification_payload')
    result = []
    for row in rows:
        if row.get('tradeDate') != expected or row.get('secCode') != code:
            raise ValueError('main_classification_date_or_code_mismatch')
        if row.get('refType') not in {'Z3', 'Z4', 'Z5', 'Z6', 'Z7', 'Z8'}:
            raise ValueError('ordinary_disclosure_is_not_investor_classification')
        categories = {}
        for key, value in row.items():
            if isinstance(value, dict) and 'investorDesc' in value:
                categories[key] = {
                    'name': value['investorDesc'],
                    'buy_yuan': float(Decimal(value['investorTxAmtB']) * 10000),
                    'sell_yuan': float(Decimal(value['investorTxAmtS']) * 10000),
                    'parent': 'A00' if key in {'A10', 'A20'} else None}
        if not categories:
            raise ValueError('missing_main_investor_categories')
        result.append({'code': code, 'ref_type': row['refType'],
                       'start_date': row.get('unnormalStart'),
                       'end_date': row.get('unnormalEnd'),
                       'kind': 'investor_categories', 'categories': categories,
                       'seat_net_yuan': None, 'institution_seat_net_yuan': None})
    return result


def broker_seat_union(buy_rows, sell_rows, trade_id):
    """Combine one reason/period; retain distinct anonymous institution rows."""
    sides = [[r for r in rows if str(r.get('TRADE_ID')) == str(trade_id)]
             for rows in (buy_rows, sell_rows)]
    if not all(sides):
        raise ValueError('missing_disclosure_side')
    def key(row):
        return (row['OPERATEDEPT_NAME'], float(row.get('BUY') or 0), float(row.get('SELL') or 0))
    rows = list(sides[0])
    overlap = Counter(key(r) for r in sides[0])
    for row in sides[1]:
        k = key(row)
        if overlap[k]:
            overlap[k] -= 1
        else:
            rows.append(row)
    if any(r['OPERATEDEPT_NAME'] in {'自然人', '其他自然人', '中小投资者', '机构'} for r in rows):
        raise ValueError('investor_categories_are_not_broker_seats')
    buy = sum(float(r.get('BUY') or 0) for r in rows)
    sell = sum(float(r.get('SELL') or 0) for r in rows)
    return {'buy': buy, 'sell': sell, 'net': buy - sell,
            'institution_net': sum(float(r.get('BUY') or 0) - float(r.get('SELL') or 0)
                                   for r in rows if r['OPERATEDEPT_NAME'] == '机构专用'),
            'connect_net': sum(float(r.get('BUY') or 0) - float(r.get('SELL') or 0)
                              for r in rows if '股通' in r['OPERATEDEPT_NAME'])}


def primary_urls(day):
    day = date.fromisoformat(day).isoformat()
    return {
        'sse_main': 'https://query.sse.com.cn/infodisplay/showTradePublicFile.do?isPagination=false&dateTx=' + day,
        'sse_star': 'https://query.sse.com.cn/marketdata/tradedata/queryKCBTradeInfo.do?tradeDate=' + day.replace('-', ''),
        'szse_first_page': 'https://www.szse.cn/api/report/ShowReport/data?SHOWTYPE=JSON&CATALOGID=1842_xxpl&txtStart=' + day + '&txtEnd=' + day + '&tab1PAGENO=1',
    }


def parse_star(payload, day):
    expected = date.fromisoformat(day).strftime('%Y%m%d')
    rows = payload.get('pageHelp', {}).get('data')
    if not isinstance(rows, list):
        raise ValueError('missing_STAR_disclosure_payload')
    result = []
    for row in rows:
        if row.get('tradeDate') != expected:
            raise ValueError('STAR_disclosure_date_mismatch')
        out = {'code': row['secCode'], 'ref_type': row['refType'],
               'start_date': row.get('unnormalStartDate'), 'end_date': row.get('unnormalEndDate')}
        if row.get('deptTxAmtB') and row.get('deptTxAmtS'):
            out['kind'] = 'broker_seats'
            for suffix, side in [('B', 'buy'), ('S', 'sell')]:
                names = row['deptName' + suffix].split(',')
                values = row['deptTxAmt' + suffix].split(',')
                if len(names) != len(values):
                    raise ValueError('STAR_seat_columns_mismatch')
                out[side] = [{'name': n, 'amount_yuan': float(Decimal(v) * 10000)}
                             for n, v in zip(names, values)]
        else:
            categories = {k: v for k, v in row.items()
                          if isinstance(v, dict) and 'investorDesc' in v}
            if not categories:
                raise ValueError('unrecognized_STAR_disclosure')
            # A10/A20 are children of A00. Never add the hierarchy into seats.
            out.update(kind='investor_categories', categories=categories,
                       seat_net_yuan=None, institution_seat_net_yuan=None)
        result.append(out)
    return result
